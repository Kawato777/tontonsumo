"""2台のArduinoからBLE Notifyを同時受信するバックグラウンドモジュール

macOS等のGUIメインスレッド制約を避けるため、専用のバックグラウンドスレッド上で
asyncio イベントループを実行し、queue.Queue 経由でメインスレッドへデータを渡します。
また macOS CoreBluetooth の名前キャッシュ対策として、adv.local_name を優先して探索します。
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import queue
import sys
import threading
import time
from typing import Dict, Optional

import config


@dataclass
class SensorPacket:
    """Arduinoから届いた1パケット分のデータ"""

    team_id: int
    tap_count: int
    mic_level: float
    tap_power: int = 50       # 叩きの強さ (0〜100)
    vib_delta_peak: float = 0.0  # 直近ウィンドウの振動ピーク生値 (0〜4095)
    mic_raw_p2p: int = 0      # 直近ウィンドウのマイクPeak-to-Peak生値 (0〜4095)
    arduino_ms: Optional[int] = None  # 任意のArduino送信時刻 [ms] (6列目)
    received_at: float = 0.0          # PC受信時刻 (time.monotonic)


@dataclass
class ConnectionStatusEvent:
    """各チームのBLE接続状態変化イベント"""

    team_id: int
    status: str  # "scanning" | "connecting" | "connected" | "disconnected" | "error"
    detail: str = ""


class DualBLEReceiver:
    """Team 1 / Team 2 の2台のArduinoと並行接続してNotifyを受信するクラス"""

    def __init__(self) -> None:
        self.packet_queue: "queue.Queue[SensorPacket]" = queue.Queue()
        self.status_queue: "queue.Queue[ConnectionStatusEvent]" = queue.Queue()

        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._main_task: Optional[asyncio.Task] = None
        self._stop_event = threading.Event()

        # 2チーム間でスキャンが競合しないよう共有キャッシュ＆ロックを使う
        self._scan_lock: Optional[asyncio.Lock] = None
        self._discovered_addresses: Dict[str, str] = {}
        self._last_scan_ts: float = 0.0
        # 接続中のクライアント参照（PC -> Arduino コマンド送信用）
        self._clients: Dict[int, object] = {}

    def start(self) -> None:
        """バックグラウンドスレッドでBLE受信を開始する"""
        if self._thread is not None and self._thread.is_alive():
            return

        self._stop_event.clear()
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(
            target=self._run_loop,
            args=(self._loop,),
            daemon=True,
            name="ble-receiver-thread",
        )
        self._thread.start()

    def stop(self) -> None:
        """BLEタスクを安全にキャンセルして切断する"""
        self._stop_event.set()
        if self._loop is not None and self._loop.is_running():
            if self._main_task is not None:
                self._loop.call_soon_threadsafe(self._main_task.cancel)
            self._loop.call_soon_threadsafe(self._loop.stop)
        if self._thread is not None:
            self._thread.join(timeout=3.0)

    def send_calibrate(self, team_id: Optional[int] = None) -> None:
        """接続中のArduinoへ振動センサのゼロ点再校正コマンド('CAL')を送る"""
        if self._loop is None or not self._loop.is_running():
            return
        targets = [team_id] if team_id is not None else [1, 2]
        for tid in targets:
            asyncio.run_coroutine_threadsafe(
                self._write_command(tid, "CAL", status_suffix="校正済"), self._loop
            )

    def send_vib_config(
        self,
        vib_threshold: float,
        vib_max_delta: float,
        tap_cooldown_ms: float,
        team_id: Optional[int] = None,
    ) -> None:
        """接続中のArduinoへ振動しきい値設定('THR:thr,max,cd')を送る"""
        if self._loop is None or not self._loop.is_running():
            return
        cmd = f"THR:{int(round(vib_threshold))},{int(round(vib_max_delta))},{int(round(tap_cooldown_ms))}"
        targets = [team_id] if team_id is not None else [1, 2]
        for tid in targets:
            asyncio.run_coroutine_threadsafe(
                self._write_command(tid, cmd), self._loop
            )

    def send_mic_config(
        self,
        noise_floor_raw: float,
        max_raw_p2p: float,
        team_id: Optional[int] = None,
    ) -> None:
        """接続中のArduinoへマイク校正設定('MIC:floor,max')を送る"""
        if self._loop is None or not self._loop.is_running():
            return
        cmd = f"MIC:{int(round(noise_floor_raw))},{int(round(max_raw_p2p))}"
        targets = [team_id] if team_id is not None else [1, 2]
        for tid in targets:
            asyncio.run_coroutine_threadsafe(
                self._write_command(tid, cmd), self._loop
            )

    async def _write_command(
        self, team_id: int, command: str, status_suffix: Optional[str] = None
    ) -> None:
        client = self._clients.get(team_id)
        if client is None or not getattr(client, "is_connected", False):
            return
        try:
            await client.write_gatt_char(
                config.COMMAND_CHARACTERISTIC_UUID,
                command.encode("utf-8"),
                response=False,
            )
            if status_suffix:
                self._emit_status(
                    team_id, "connected", f"{config.TEAM_DEVICE_NAMES[team_id]} ({status_suffix})"
                )
        except Exception:
            # 旧スケッチ（コマンドCharacteristic未搭載）でもエラーで落ちないよう無視
            pass
    def _run_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        if sys.platform.startswith("win"):
            asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        asyncio.set_event_loop(loop)
        self._scan_lock = asyncio.Lock()
        self._main_task = loop.create_task(self._run_all_teams())
        try:
            loop.run_forever()
        finally:
            pending = asyncio.all_tasks(loop)
            for task in pending:
                task.cancel()
            if pending:
                loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            loop.close()

    def _emit_status(self, team_id: int, status: str, detail: str = "") -> None:
        self.status_queue.put(ConnectionStatusEvent(team_id=team_id, status=status, detail=detail))

    async def _run_all_teams(self) -> None:
        try:
            await asyncio.gather(
                self._team_worker(1),
                self._team_worker(2),
            )
        except asyncio.CancelledError:
            pass

    async def _resolve_address(self, team_id: int) -> Optional[str]:
        """設定されたアドレス、または adv.local_name / dev.name のスキャンから接続先を取得"""
        manual_addr = config.TEAM_DEVICE_ADDRESSES.get(team_id)
        if manual_addr:
            return manual_addr

        from bleak import BleakScanner

        target_name = config.TEAM_DEVICE_NAMES[team_id]
        self._emit_status(team_id, "scanning", f"'{target_name}' 探索中")

        assert self._scan_lock is not None
        async with self._scan_lock:
            # 直近2秒以内のスキャン結果にすでに見つかっていれば再利用（2台同時起動を高速化）
            now = time.monotonic()
            if (
                target_name in self._discovered_addresses
                and (now - self._last_scan_ts) < 2.0
            ):
                return self._discovered_addresses[target_name]

            discovered = await BleakScanner.discover(
                timeout=config.BLE_SCAN_TIMEOUT_SEC, return_adv=True
            )
            self._last_scan_ts = time.monotonic()
            self._discovered_addresses.clear()

            target_names = set(config.TEAM_DEVICE_NAMES.values())
            for addr, (dev, adv) in discovered.items():
                if adv.local_name in target_names:
                    self._discovered_addresses[adv.local_name] = addr
                elif dev.name in target_names:
                    self._discovered_addresses[dev.name] = addr

            return self._discovered_addresses.get(target_name)

    async def _team_worker(self, team_id: int) -> None:
        """1チーム分の接続・Notify購読・自動再接続ループ"""
        from bleak import BleakClient

        def handle_notify(_sender: int, data: bytearray) -> None:
            try:
                text = data.decode("utf-8").strip()
                parts = [p.strip() for p in text.split(",")]
                if len(parts) < 2:
                    return
                tap_count = int(float(parts[0]))
                mic_level = float(parts[1])
                tap_power = int(float(parts[2])) if len(parts) >= 3 else 50
                tap_power = max(0, min(100, tap_power))
                vib_delta_peak = float(parts[3]) if len(parts) >= 4 else 0.0
                mic_raw_p2p = int(float(parts[4])) if len(parts) >= 5 else 0
                arduino_ms = int(float(parts[5])) if len(parts) >= 6 else None
                self.packet_queue.put(
                    SensorPacket(
                        team_id=team_id,
                        tap_count=tap_count,
                        mic_level=mic_level,
                        tap_power=tap_power,
                        vib_delta_peak=vib_delta_peak,
                        mic_raw_p2p=mic_raw_p2p,
                        arduino_ms=arduino_ms,
                        received_at=time.monotonic(),
                    )
                )
            except (ValueError, UnicodeDecodeError):
                pass

        while not self._stop_event.is_set():
            try:
                address = await self._resolve_address(team_id)
                if address is None:
                    self._emit_status(team_id, "disconnected", "未検出・再スキャン待ち")
                    await asyncio.sleep(config.BLE_RECONNECT_INTERVAL_SEC)
                    continue

                self._emit_status(team_id, "connecting", "接続中...")
                disconnected_event = asyncio.Event()

                def on_disconnect(_client: BleakClient) -> None:
                    disconnected_event.set()

                async with BleakClient(
                    address, disconnected_callback=on_disconnect
                ) as client:
                    self._clients[team_id] = client
                    self._emit_status(team_id, "connected", config.TEAM_DEVICE_NAMES[team_id])
                    await client.start_notify(
                        config.NOTIFY_CHARACTERISTIC_UUID, handle_notify
                    )
                    try:
                        while not self._stop_event.is_set() and not disconnected_event.is_set():
                            await asyncio.sleep(0.2)
                    finally:
                        self._clients.pop(team_id, None)
                        if client.is_connected:
                            await client.stop_notify(config.NOTIFY_CHARACTERISTIC_UUID)

                self._emit_status(team_id, "disconnected", "切断・再接続待ち")
            except asyncio.CancelledError:
                break
            except Exception as exc:
                self._emit_status(team_id, "error", str(exc)[:32])
                await asyncio.sleep(config.BLE_RECONNECT_INTERVAL_SEC)


if __name__ == "__main__":
    """単体テスト: 2台のArduinoからの受信データをコンソール表示"""
    receiver = DualBLEReceiver()
    receiver.start()
    print("Starting dual BLE receiver test... (Ctrl+C to stop)")
    latest_status: Dict[int, str] = {1: "init", 2: "init"}
    try:
        while True:
            while not receiver.status_queue.empty():
                ev = receiver.status_queue.get_nowait()
                latest_status[ev.team_id] = f"{ev.status} ({ev.detail})"
                print(f"[Team {ev.team_id} STATUS] {latest_status[ev.team_id]}")
            while not receiver.packet_queue.empty():
                pkt = receiver.packet_queue.get_nowait()
                print(
                    f"[Team {pkt.team_id} DATA] tap_count={pkt.tap_count}, "
                    f"mic_level={pkt.mic_level:.1f}, tap_power={pkt.tap_power}"
                )
            time.sleep(0.05)
    except KeyboardInterrupt:
        print("\nStopping BLE receiver...")
    finally:
        receiver.stop()
