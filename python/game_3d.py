"""息ぴったり！応援トントン相撲 3D (TONTON SUMO 3D)

【必要なパッケージ】
  pip install pygame-ce
  (Arduino BLE実機接続も使う場合のみ: pip install bleak)

【実行方法】
  1. キーボード対戦モード (PC単体・Arduino不要):
       python game_3d.py
  2. BLE実機接続モード (Arduino 2台: tontonsumo_1 / tontonsumo_2):
       python game_3d.py --ble

【キーボード操作】
  赤チーム (東・左):
    [S] 弱ドン / [A] 中ドン / [D] 強ドン   |  [W] 掛け声「ヨイショ！」(長押しで叫びっぱなし実験可)
  青チーム (西・右):
    [K] 弱ドン / [L] 中ドン / [J] 強ドン   |  [O] 掛け声「ヨイショ！」(長押しで叫びっぱなし実験可)
  共通操作:
    [SPACE] 取り組み開始・再戦  |  [C] 個人差キャリブレーション(5秒)
    [M] 音ON/OFF  |  [R] 待機画面へ戻る  |  [ESC] 終了

【ゲームルール要点】
  - 100 BPM のリズムに合わせて叩き、同じタイミングで応援役が声を合わせると「息ぴったり！」ボーナス。
  - 叫びっぱなしは「声枯れ(息継ぎ警告)」になり、タイミング合わせの方が強い。
  - 1拍に1回まで有効（連打対策）。1拍休むと次の攻撃が「ため攻撃(x1.55)」になる。
  - 息ぴったり3回で必殺技「どすこいバースト」発動：「ドン・ドン・休み・ドーン！」のリズム演奏。
  - 相手の必殺技中、防御側は「休み」拍を休んで最後の「ドーン！」に弱打＋短発声で「踏ん張り」(65%軽減)。
  - 1試合45秒。残り10秒は「大一番」で必殺ゲージが1.5倍たまりやすくなる。
"""

from __future__ import annotations

import argparse
from array import array
import asyncio
from dataclasses import dataclass, field
import math
import os
import queue
import random
import sys
import threading
import time
from typing import Dict, List, Optional, Tuple

import pygame


# =========================================================================
# 1. 設定・ゲームバランス定数（現場テスト時にここを調整）
# =========================================================================
WINDOW_WIDTH = 1280
WINDOW_HEIGHT = 780
FPS = 60
WINDOW_TITLE = "息ぴったり！応援トントン相撲 3D"

# リズム・試合時間
BPM = 100.0
BEAT_SEC = 60.0 / BPM                # 0.600秒 / 拍
MATCH_DURATION_SEC = 45.0            # 1試合 45秒
CLIMAX_REMAINING_SEC = 10.0          # 残り10秒は「大一番」
COUNTDOWN_BEATS = 4                  # 開始前のカウントダウン拍数 (3, 2, 1, はっけよい!)
CALIBRATION_DURATION_SEC = 5.0       # 個人差キャリブレーション秒数

# タイミング判定ウィンドウ [秒]
PERFECT_WINDOW_SEC = 0.11            # ビタ押し (PERFECT)
GOOD_WINDOW_SEC = 0.21               # リズムOK (GOOD)
VOICE_SYNC_WINDOW_SEC = 0.22         # 叩きと掛け声の許容ズレ
VOICE_POST_GRACE_SEC = 0.16          # 叩き直後の「後追い掛け声」受付猶予

# 掛け声（立ち上がり）検出・叫びっぱなし対策
MIC_LEVEL_MAX = 1000.0
VOICE_ONSET_ABS = 260.0              # 発声とみなす最小音量 (0〜1000)
VOICE_ONSET_DELTA = 120.0            # 直近平均からの急上昇しきい値
VOICE_RESET_LEVEL = 180.0            # 次の発声を受け付けるための静寂レベル
VOICE_HOLD_FATIGUE_SEC = 0.48        # これ以上大声継続で「叫びっぱなし」判定
VOICE_TAP_BLEED_GUARD_SEC = 0.025    # BLE実機時: 叩き直後の打撃音回り込みガード(任意調整)

# 叩き強さ (0〜100)
TAP_POWER_CAP = 100
TAP_POWER_WEAK_MAX = 55              # 「踏ん張り」防御で許可される弱打の上限
TAP_POWER_MIN_MULT = 0.72
TAP_POWER_MAX_MULT = 1.35            # 強打の上限を抑え、リズム＆同期を強くする

# 押し出し力・土俵設定
DOHYO_LIMIT = 100.0                  # -100(東/赤土俵際) ～ +100(西/青土俵際)
BASE_PUSH_POWER = 5.2                # 基本押し出し力
RHYTHM_MULT_PERFECT = 1.30           # PERFECT倍率
RHYTHM_MULT_GOOD = 1.05              # GOOD倍率
RHYTHM_MULT_OFFBEAT = 0.45           # リズム外れ倍率
SYNC_BONUS_MULT = 1.55               # 「息ぴったり！」掛け声ボーナス倍率
SYNC_POST_BONUS_ADD = 0.55           # 後追い掛け声成立時の追加押し出し割合
CHARGE_BONUS_MULT = 1.55             # 「ため攻撃」倍率 (1段階)

# 必殺技「どすこいバースト」＆ 防御「踏ん張り」
BURST_REQUIRED_GAUGE = 3.0           # 満タン値 (通常: 息ぴったり3回 / 大一番: 2回)
BURST_GAUGE_GAIN_NORMAL = 1.0
BURST_GAUGE_GAIN_CLIMAX = 1.5
BURST_BASE_PUSH = 34.0               # 必殺技大成功時の押し出し力
BURST_NO_VOICE_PUSH = 14.0           # 最後の掛け声だけズレたときの強攻撃
GUARD_DAMAGE_REDUCTION = 0.65        # 踏ん張り成功時の威力カット率 (65%軽減)

# BLE設定 (既存 Arduino スケッチ tontonsumo_controller.ino と互換)
BLE_SERVICE_UUID = "F000AC00-0451-4000-B000-000000000000"
BLE_NOTIFY_UUID = "F000AC01-0451-4000-B000-000000000000"
BLE_DEVICE_NAMES = {1: "tontonsumo_1", 2: "tontonsumo_2"}
BLE_SCAN_TIMEOUT_SEC = 4.0
BLE_RECONNECT_INTERVAL_SEC = 2.0

# カラーパレット
COL_BG_TOP = (16, 20, 34)
COL_BG_BOT = (30, 36, 56)
COL_PANEL = (26, 31, 48)
COL_PANEL_BORDER = (74, 86, 120)
COL_TEXT = (246, 244, 238)
COL_MUTED = (162, 172, 198)
COL_GOLD = (248, 204, 72)
COL_GREEN = (74, 218, 140)
COL_CYAN = (82, 214, 248)
COL_ORANGE = (255, 132, 62)
COL_RED_WARN = (246, 82, 82)

TEAM_STYLE = {
    1: {
        "name": "赤チーム（東）",
        "short": "東・赤",
        "primary": (228, 72, 72),
        "light": (255, 142, 132),
        "dark": (138, 32, 38),
        "mawashi": (198, 34, 46),
        "skin": (236, 186, 150),
    },
    2: {
        "name": "青チーム（西）",
        "short": "西・青",
        "primary": (64, 142, 244),
        "light": (136, 196, 255),
        "dark": (30, 72, 148),
        "mawashi": (34, 96, 202),
        "skin": (234, 182, 146),
    },
}


# =========================================================================
# 2. フォント＆シンセサイザー（外部アセット不要）
# =========================================================================
_FONT_CACHE: Dict[Tuple[int, bool], pygame.font.Font] = {}
_MAC_BOLD_FONTS = [
    "/System/Library/Fonts/ヒラギノ角ゴシック W8.ttc",
    "/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
]
_MAC_REG_FONTS = [
    "/System/Library/Fonts/ヒラギノ丸ゴ ProN W4.ttc",
    "/System/Library/Fonts/ヒラギノ角ゴシック W4.ttc",
    "/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
]


def get_font(size: int, bold: bool = False) -> pygame.font.Font:
    key = (size, bold)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    for path in (_MAC_BOLD_FONTS if bold else _MAC_REG_FONTS):
        if os.path.exists(path):
            f = pygame.font.Font(path, size)
            _FONT_CACHE[key] = f
            return f
    for name in ("meiryo", "yugothic", "msgothic", "notosanscjkjp", "hiraginosans"):
        matched = pygame.font.match_font(name, bold=bold)
        if matched:
            f = pygame.font.Font(matched, size)
            _FONT_CACHE[key] = f
            return f
    f = pygame.font.SysFont(None, size, bold=bold)
    _FONT_CACHE[key] = f
    return f


class SoundBank:
    """外部WAVファイル不要の和太鼓・拍子木・SEシンセサイザー"""

    def __init__(self) -> None:
        self.enabled = False
        self.muted = False
        self.sounds: Dict[str, pygame.mixer.Sound] = {}
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=22050, size=-16, channels=1, buffer=512)
            self._build_sounds()
            self.enabled = True
        except Exception:
            self.enabled = False

    def _make_sound(self, samples: List[float]) -> pygame.mixer.Sound:
        buf = array("h", (max(-32767, min(32767, int(s * 32767))) for s in samples))
        return pygame.mixer.Sound(buffer=buf.tobytes())

    def _build_sounds(self) -> None:
        sr = 22050

        # 拍子木 (リズムの拍: カン！)
        def woodblock(freq: float, dur: float, vol: float) -> pygame.mixer.Sound:
            n = int(sr * dur)
            out = []
            for i in range(n):
                t = i / sr
                env = math.exp(-t * 36.0)
                val = (math.sin(math.tau * freq * t) + 0.45 * math.sin(math.tau * freq * 2.13 * t)) * env * vol
                out.append(val)
            return self._make_sound(out)

        # 和太鼓 (ドン！)
        def taiko(f_start: float, f_end: float, dur: float, vol: float) -> pygame.mixer.Sound:
            n = int(sr * dur)
            out = []
            phase = 0.0
            for i in range(n):
                t = i / sr
                frac = min(1.0, t / dur)
                freq = f_start + (f_end - f_start) * (frac ** 0.5)
                phase += math.tau * freq / sr
                env = math.exp(-t * (10.5 if dur < 0.25 else 5.5))
                punch = math.sin(math.tau * 320.0 * t) * math.exp(-t * 65.0) * 0.35
                out.append((math.sin(phase) + punch) * env * vol)
            return self._make_sound(out)

        # キラッ (息ぴったり / ため完了 / ガード)
        def chime(freqs: List[float], dur: float, vol: float) -> pygame.mixer.Sound:
            n = int(sr * dur)
            out = []
            for i in range(n):
                t = i / sr
                env = math.exp(-t * 9.0)
                val = 0.0
                for idx, f in enumerate(freqs):
                    shift = max(0.0, t - idx * 0.045)
                    if t >= idx * 0.045:
                        val += math.sin(math.tau * f * shift) * math.exp(-shift * 11.0)
                out.append((val / max(1, len(freqs))) * env * vol)
            return self._make_sound(out)

        self.sounds["beat_strong"] = woodblock(980.0, 0.09, 0.32)
        self.sounds["beat_weak"] = woodblock(740.0, 0.07, 0.20)
        self.sounds["tap"] = taiko(160.0, 68.0, 0.16, 0.48)
        self.sounds["tap_strong"] = taiko(185.0, 58.0, 0.22, 0.62)
        self.sounds["sync"] = chime([587.3, 880.0, 1174.7], 0.28, 0.45)
        self.sounds["charge"] = chime([440.0, 659.3], 0.20, 0.28)
        self.sounds["burst_cue"] = woodblock(1220.0, 0.11, 0.42)
        self.sounds["burst_hit"] = taiko(220.0, 46.0, 0.45, 0.85)
        self.sounds["burst_fail"] = taiko(110.0, 48.0, 0.25, 0.35)
        self.sounds["guard"] = chime([392.0, 523.3, 784.0], 0.30, 0.50)
        self.sounds["win"] = chime([523.3, 659.3, 784.0, 1046.5], 0.65, 0.55)

    def play(self, name: str) -> None:
        if self.enabled and not self.muted and name in self.sounds:
            try:
                self.sounds[name].play()
            except Exception:
                pass


# =========================================================================
# 3. 組み込みBLEレシーバー（--ble 指定時のみ bleak を使用）
# =========================================================================
@dataclass
class SensorPacket:
    team_id: int
    tap_count: int
    mic_level: float
    tap_power: int = 50
    arduino_ms: Optional[int] = None
    received_at: float = 0.0


@dataclass
class BLEStatusEvent:
    team_id: int
    status: str
    detail: str = ""


class DualBLEReceiver:
    """2台のArduino (tontonsumo_1 / tontonsumo_2) から同時Notify受信"""

    def __init__(self) -> None:
        self.packet_queue: "queue.Queue[SensorPacket]" = queue.Queue()
        self.status_queue: "queue.Queue[BLEStatusEvent]" = queue.Queue()
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._main_task: Optional[asyncio.Task] = None
        self._stop_event = threading.Event()
        self._scan_lock: Optional[asyncio.Lock] = None
        self._discovered: Dict[str, str] = {}
        self._last_scan_ts = 0.0

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(
            target=self._run_loop, args=(self._loop,), daemon=True, name="ble-thread"
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._loop is not None and self._loop.is_running():
            if self._main_task is not None:
                self._loop.call_soon_threadsafe(self._main_task.cancel)
            self._loop.call_soon_threadsafe(self._loop.stop)
        if self._thread is not None:
            self._thread.join(timeout=3.0)

    def _run_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        if sys.platform.startswith("win"):
            asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        asyncio.set_event_loop(loop)
        self._scan_lock = asyncio.Lock()
        self._main_task = loop.create_task(self._run_all())
        try:
            loop.run_forever()
        finally:
            pending = asyncio.all_tasks(loop)
            for t in pending:
                t.cancel()
            if pending:
                loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            loop.close()

    def _emit_status(self, team_id: int, status: str, detail: str = "") -> None:
        self.status_queue.put(BLEStatusEvent(team_id, status, detail))

    async def _run_all(self) -> None:
        try:
            await asyncio.gather(self._worker(1), self._worker(2))
        except asyncio.CancelledError:
            pass

    async def _resolve_address(self, team_id: int) -> Optional[str]:
        from bleak import BleakScanner

        target_name = BLE_DEVICE_NAMES[team_id]
        self._emit_status(team_id, "scanning", f"'{target_name}' 探索中")
        assert self._scan_lock is not None
        async with self._scan_lock:
            now = time.monotonic()
            if target_name in self._discovered and (now - self._last_scan_ts) < 2.0:
                return self._discovered[target_name]
            discovered = await BleakScanner.discover(timeout=BLE_SCAN_TIMEOUT_SEC, return_adv=True)
            self._last_scan_ts = time.monotonic()
            self._discovered.clear()
            targets = set(BLE_DEVICE_NAMES.values())
            for addr, (dev, adv) in discovered.items():
                if adv.local_name in targets:
                    self._discovered[adv.local_name] = addr
                elif dev.name in targets:
                    self._discovered[dev.name] = addr
            return self._discovered.get(target_name)

    async def _worker(self, team_id: int) -> None:
        from bleak import BleakClient

        def on_notify(_sender: int, data: bytearray) -> None:
            try:
                parts = [p.strip() for p in data.decode("utf-8").strip().split(",")]
                if len(parts) < 2:
                    return
                tap_count = int(float(parts[0]))
                mic_level = float(parts[1])
                tap_power = max(0, min(100, int(float(parts[2])))) if len(parts) >= 3 else 50
                arduino_ms = int(float(parts[3])) if len(parts) >= 4 else None
                self.packet_queue.put(
                    SensorPacket(
                        team_id=team_id,
                        tap_count=tap_count,
                        mic_level=mic_level,
                        tap_power=tap_power,
                        arduino_ms=arduino_ms,
                        received_at=time.monotonic(),
                    )
                )
            except (ValueError, UnicodeDecodeError):
                pass

        while not self._stop_event.is_set():
            try:
                addr = await self._resolve_address(team_id)
                if addr is None:
                    self._emit_status(team_id, "disconnected", "未検出・再スキャン")
                    await asyncio.sleep(BLE_RECONNECT_INTERVAL_SEC)
                    continue
                self._emit_status(team_id, "connecting", "接続中...")
                disc_ev = asyncio.Event()
                async with BleakClient(addr, disconnected_callback=lambda _c: disc_ev.set()) as client:
                    self._emit_status(team_id, "connected", BLE_DEVICE_NAMES[team_id])
                    await client.start_notify(BLE_NOTIFY_UUID, on_notify)
                    try:
                        while not self._stop_event.is_set() and not disc_ev.is_set():
                            await asyncio.sleep(0.2)
                    finally:
                        if client.is_connected:
                            await client.stop_notify(BLE_NOTIFY_UUID)
                self._emit_status(team_id, "disconnected", "切断・再接続待ち")
            except asyncio.CancelledError:
                break
            except Exception as exc:
                self._emit_status(team_id, "error", str(exc)[:28])
                await asyncio.sleep(BLE_RECONNECT_INTERVAL_SEC)


# =========================================================================
# 4. 軽量 3D ソフトウェアレンダリングエンジン (Pure Python + Pygame)
# =========================================================================
Vec3 = Tuple[float, float, float]
ColorRGB = Tuple[int, int, int]


def v_sub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def v_add(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def v_cross(a: Vec3, b: Vec3) -> Vec3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def v_dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def v_norm(a: Vec3) -> Vec3:
    length = math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])
    if length < 1e-8:
        return (0.0, 1.0, 0.0)
    return (a[0] / length, a[1] / length, a[2] / length)


def shade_color(base: ColorRGB, intensity: float) -> ColorRGB:
    k = max(0.22, min(1.25, intensity))
    return (
        max(0, min(255, int(base[0] * k))),
        max(0, min(255, int(base[1] * k))),
        max(0, min(255, int(base[2] * k))),
    )


def rotate_point(p: Vec3, rx: float = 0.0, ry: float = 0.0, rz: float = 0.0) -> Vec3:
    x, y, z = p
    if rz:
        cz, sz = math.cos(rz), math.sin(rz)
        x, y = x * cz - y * sz, x * sz + y * cz
    if rx:
        cx, sx = math.cos(rx), math.sin(rx)
        y, z = y * cx - z * sx, y * sx + z * cx
    if ry:
        cy, sy = math.cos(ry), math.sin(ry)
        x, z = x * cy + z * sy, -x * sy + z * cy
    return (x, y, z)


class Renderer3D:
    """透視投影・フラットシェーディング・Zソートによる3Dシーン描画器"""

    def __init__(self, width: int, height: int, fov_deg: float = 46.0) -> None:
        self.width = width
        self.height = height
        self.cx = width * 0.5
        self.cy = height * 0.40
        self.focal = (height * 0.5) / math.tan(math.radians(fov_deg * 0.5))
        self.light_dir = v_norm((0.42, 0.84, 0.48))

        self.cam_pos: Vec3 = (0.0, 5.8, 12.2)
        self.cam_right: Vec3 = (1.0, 0.0, 0.0)
        self.cam_up: Vec3 = (0.0, 1.0, 0.0)
        self.cam_fwd: Vec3 = (0.0, 0.0, -1.0)
        self._draw_items: List[Tuple[float, str, tuple]] = []

    def set_camera(self, pos: Vec3, target: Vec3) -> None:
        self.cam_pos = pos
        fwd = v_norm(v_sub(target, pos))
        world_up = (0.0, 1.0, 0.0)
        right = v_norm(v_cross(fwd, world_up))
        up = v_cross(right, fwd)
        self.cam_fwd = fwd
        self.cam_right = right
        self.cam_up = up

    def begin_frame(self) -> None:
        self._draw_items.clear()

    def project(self, p: Vec3) -> Optional[Tuple[float, float, float]]:
        rel = v_sub(p, self.cam_pos)
        vx = v_dot(rel, self.cam_right)
        vy = v_dot(rel, self.cam_up)
        vz = v_dot(rel, self.cam_fwd)
        if vz <= 0.35:
            return None
        inv_z = self.focal / vz
        sx = self.cx + vx * inv_z
        sy = self.cy - vy * inv_z
        return (sx, sy, vz)

    def add_face(
        self,
        verts: List[Vec3],
        color: ColorRGB,
        outline: Optional[ColorRGB] = None,
        cull_backface: bool = True,
        unlit: bool = False,
        z_bias: float = 0.0,
    ) -> None:
        if len(verts) < 3:
            return
        # 法線計算（反時計回りが表）
        e1 = v_sub(verts[1], verts[0])
        e2 = v_sub(verts[2], verts[0])
        normal = v_norm(v_cross(e1, e2))

        if cull_backface:
            to_cam = v_sub(self.cam_pos, verts[0])
            if v_dot(normal, to_cam) <= 0.0:
                return

        proj_pts: List[Tuple[float, float]] = []
        z_sum = 0.0
        for v in verts:
            pr = self.project(v)
            if pr is None:
                return
            proj_pts.append((pr[0], pr[1]))
            z_sum += pr[2]

        avg_z = (z_sum / len(verts)) + z_bias
        if unlit:
            lit_col = color
        else:
            ndotl = max(0.0, v_dot(normal, self.light_dir))
            lit_col = shade_color(color, 0.44 + 0.68 * ndotl)

        self._draw_items.append((avg_z, "poly", (proj_pts, lit_col, outline)))

    def add_line(self, p1: Vec3, p2: Vec3, color: ColorRGB, width: int = 2, z_bias: float = -0.05) -> None:
        pr1 = self.project(p1)
        pr2 = self.project(p2)
        if pr1 is None or pr2 is None:
            return
        avg_z = (pr1[2] + pr2[2]) * 0.5 + z_bias
        self._draw_items.append((avg_z, "line", ((pr1[0], pr1[1]), (pr2[0], pr2[1]), color, width)))

    def add_sphere_dot(self, center: Vec3, radius_3d: float, color: ColorRGB, z_bias: float = -0.02) -> None:
        pr = self.project(center)
        if pr is None:
            return
        r_px = max(1.5, (radius_3d * self.focal) / pr[2])
        self._draw_items.append((pr[2] + z_bias, "circle", ((pr[0], pr[1]), r_px, color)))

    def add_box(
        self,
        center: Vec3,
        size: Vec3,
        color: ColorRGB,
        rot: Vec3 = (0.0, 0.0, 0.0),
        outline: Optional[ColorRGB] = None,
        z_bias: float = 0.0,
    ) -> None:
        hx, hy, hz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
        local = [
            (-hx, -hy, -hz), (hx, -hy, -hz), (hx, hy, -hz), (-hx, hy, -hz),
            (-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz),
        ]
        rx, ry, rz = rot
        world = [v_add(rotate_point(v, rx, ry, rz), center) for v in local]
        # 6面（外向き反時計回り）
        faces = [
            [world[4], world[5], world[6], world[7]],  # Front (+Z)
            [world[1], world[0], world[3], world[2]],  # Back (-Z)
            [world[0], world[4], world[7], world[3]],  # Left (-X)
            [world[5], world[1], world[2], world[6]],  # Right (+X)
            [world[7], world[6], world[2], world[3]],  # Top (+Y)
            [world[0], world[1], world[5], world[4]],  # Bottom (-Y)
        ]
        for f in faces:
            self.add_face(f, color, outline=outline, z_bias=z_bias)

    def add_cylinder(
        self,
        center: Vec3,
        radius_top: float,
        radius_bot: float,
        height: float,
        segments: int,
        color: ColorRGB,
        rot: Vec3 = (0.0, 0.0, 0.0),
        top_color: Optional[ColorRGB] = None,
        outline: Optional[ColorRGB] = None,
        z_bias: float = 0.0,
    ) -> None:
        hy = height * 0.5
        rx, ry, rz = rot
        top_ring: List[Vec3] = []
        bot_ring: List[Vec3] = []
        for i in range(segments):
            ang = (math.tau * i) / segments
            ca, sa = math.cos(ang), math.sin(ang)
            tp = v_add(rotate_point((ca * radius_top, hy, sa * radius_top), rx, ry, rz), center)
            bp = v_add(rotate_point((ca * radius_bot, -hy, sa * radius_bot), rx, ry, rz), center)
            top_ring.append(tp)
            bot_ring.append(bp)

        # 側面（外向き法線になるよう反時計回り）
        for i in range(segments):
            nxt = (i + 1) % segments
            self.add_face(
                [bot_ring[nxt], bot_ring[i], top_ring[i], top_ring[nxt]],
                color,
                outline=outline,
                z_bias=z_bias,
            )
        # 上面（反時計回り: 外向き +Y）
        self.add_face(
            list(reversed(top_ring)),
            top_color if top_color is not None else color,
            outline=outline,
            z_bias=z_bias,
        )
        # 底面（外向き -Y）
        self.add_face(
            bot_ring,
            color,
            outline=outline,
            z_bias=z_bias,
        )

    def add_ring_3d(
        self,
        center: Vec3,
        radius: float,
        color: ColorRGB,
        segments: int = 24,
        width: int = 3,
        z_bias: float = -0.08,
    ) -> None:
        pts: List[Vec3] = []
        for i in range(segments):
            ang = math.tau * i / segments
            pts.append((center[0] + math.cos(ang) * radius, center[1], center[2] + math.sin(ang) * radius))
        for i in range(segments):
            self.add_line(pts[i], pts[(i + 1) % segments], color, width=width, z_bias=z_bias)

    def flush(self, screen: pygame.Surface) -> None:
        # 奥 (大きいZ) から手前 (小さいZ) へ描画
        self._draw_items.sort(key=lambda item: item[0], reverse=True)
        for _z, kind, data in self._draw_items:
            if kind == "poly":
                pts, col, outline = data
                pygame.draw.polygon(screen, col, pts)
                if outline is not None:
                    pygame.draw.polygon(screen, outline, pts, 1)
            elif kind == "line":
                p1, p2, col, w = data
                pygame.draw.line(screen, col, p1, p2, w)
            elif kind == "circle":
                pos, rad, col = data
                pygame.draw.circle(screen, col, (int(pos[0]), int(pos[1])), max(1, int(rad)))


# =========================================================================
# 5. ゲーム状態データ構造（厳密なルール・不具合防止設計）
# =========================================================================
@dataclass
class PendingSyncTap:
    """叩いた直後に「後追い掛け声」を待つためのバッファ"""
    tap_time: float
    expire_time: float
    base_push: float
    was_charged: bool
    rhythm_grade: str


@dataclass
class Particle3D:
    x: float
    y: float
    z: float
    vx: float
    vy: float
    vz: float
    color: ColorRGB
    radius: float
    life: float
    max_life: float


@dataclass
class Shockwave3D:
    x: float
    y: float
    z: float
    radius: float
    max_radius: float
    color: ColorRGB
    life: float
    max_life: float


@dataclass
class FloatingBanner:
    x: float
    y: float
    vy: float
    text: str
    color: ColorRGB
    size: int
    life: float
    max_life: float


@dataclass
class BurstSequence:
    """必殺技「どすこいバースト（ドン・ドン・休み・ドーン！）」＋防御「踏ん張り」の排他ステート"""
    attacker_id: int
    defender_id: int
    start_beat: int                  # Step 0 の拍番号 (予告後に開始)
    step_status: Dict[int, str] = field(default_factory=lambda: {0: "pending", 1: "pending", 2: "pending", 3: "pending"})
    step3_tap_ok: bool = False
    step3_voice_ok: bool = False
    step3_tap_power: int = 80
    # 防御側「踏ん張り」管理
    guard_rest_ok: bool = True       # Step 2 で叩かなければ True のまま
    guard_tap_ok: bool = False       # Step 3 で弱打成功
    guard_voice_ok: bool = False     # Step 3 で短発声成功
    guard_succeeded: bool = False
    resolved: bool = False


@dataclass
class TeamState:
    team_id: int
    # BLE / 入力状態
    ble_status: str = "mock"
    ble_detail: str = "キーボード対戦"
    last_ble_tap_count: Optional[int] = None
    arduino_clock_offset: Optional[float] = None

    # 個人差キャリブレーション係数 (基準値で正規化)
    tap_calib_peak: float = 95.0
    mic_calib_peak: float = 820.0
    calib_samples_tap: List[float] = field(default_factory=list)
    calib_samples_mic: List[float] = field(default_factory=list)

    # マイク・発声立ち上がり検出（叫びっぱなし対策）
    raw_mic_level: float = 0.0
    smooth_mic: float = 0.0
    mic_baseline: float = 40.0
    voice_active: bool = False
    voice_hold_time: float = 0.0
    voice_fatigued: bool = False
    last_voice_onset_time: float = -10.0
    last_voice_onset_used: bool = True
    voice_flash_timer: float = 0.0

    # リズム・ため・必殺ゲージ
    last_consumed_beat: int = -999
    last_any_tap_beat: int = -999
    last_tap_time: float = -10.0
    charge_ready: bool = False
    burst_gauge: float = 0.0
    sync_streak: int = 0
    pending_sync: Optional[PendingSyncTap] = None

    # 3Dアニメーション用
    hop_timer: float = 0.0
    hop_power: float = 0.0
    lunge: float = 0.0
    arm_punch: float = 0.0
    crouch_guard: float = 0.0
    hurt_recoil: float = 0.0
    last_judge_text: str = ""
    last_judge_color: ColorRGB = COL_TEXT
    last_judge_timer: float = 0.0

    # 試合統計（シンクロ率＆称号用）
    tap_attempts: int = 0
    rhythm_hits: int = 0
    sync_successes: int = 0
    max_sync_streak: int = 0
    charged_hits: int = 0
    burst_successes: int = 0
    guard_successes: int = 0
    voice_onsets_total: int = 0
    voice_missed_or_fatigued: int = 0
    spam_taps: int = 0
    recent_sync_window: List[bool] = field(default_factory=list)

    def reset_for_match(self) -> None:
        self.voice_active = False
        self.voice_hold_time = 0.0
        self.voice_fatigued = False
        self.last_voice_onset_time = -10.0
        self.last_voice_onset_used = True
        self.voice_flash_timer = 0.0
        self.last_consumed_beat = -999
        self.last_any_tap_beat = -999
        self.last_tap_time = -10.0
        self.charge_ready = False
        self.burst_gauge = 0.0
        self.sync_streak = 0
        self.pending_sync = None
        self.hop_timer = 0.0
        self.hop_power = 0.0
        self.lunge = 0.0
        self.arm_punch = 0.0
        self.crouch_guard = 0.0
        self.hurt_recoil = 0.0
        self.last_judge_text = ""
        self.last_judge_timer = 0.0
        self.tap_attempts = 0
        self.rhythm_hits = 0
        self.sync_successes = 0
        self.max_sync_streak = 0
        self.charged_hits = 0
        self.burst_successes = 0
        self.guard_successes = 0
        self.voice_onsets_total = 0
        self.voice_missed_or_fatigued = 0
        self.spam_taps = 0
        self.recent_sync_window.clear()

    @property
    def sync_rate_pct(self) -> int:
        if not self.recent_sync_window:
            return 0
        hits = sum(1 for ok in self.recent_sync_window if ok)
        return int(round(100.0 * hits / len(self.recent_sync_window)))

    @property
    def overall_sync_pct(self) -> int:
        if self.tap_attempts <= 0:
            return 0
        return int(round(100.0 * self.sync_successes / self.tap_attempts))

    def record_sync_result(self, synced: bool) -> None:
        self.recent_sync_window.append(synced)
        if len(self.recent_sync_window) > 8:
            self.recent_sync_window.pop(0)

    def compute_title(self, is_winner: bool) -> Tuple[str, str]:
        """試合後の称号と一言コメント"""
        pct = self.overall_sync_pct
        if self.sync_successes >= 4 and pct >= 68:
            return ("阿吽の呼吸", f"シンクロ率 {pct}%！完璧なコンビネーション！")
        if self.burst_successes >= 2:
            return ("どすこい演奏家", f"必殺バースト {self.burst_successes} 回炸裂！")
        if self.guard_successes >= 1:
            return ("鉄壁の踏ん張り", f"相手の必殺技を {self.guard_successes} 回見事に耐えた！")
        if self.charged_hits >= 3 and self.charged_hits >= max(1, self.rhythm_hits) * 0.35:
            return ("一撃必殺", f"ため攻撃 {self.charged_hits} 回！狙い澄ました一撃！")
        if self.voice_missed_or_fatigued >= 4 and pct < 45:
            return ("空回り応援団", "声は立派だがタイミングがズレがち！？")
        if self.spam_taps >= 6:
            return ("暴走連打マシーン", f"連打無効 {self.spam_taps} 回！リズムを聴こう！")
        if is_winner:
            return ("土俵の覇者", "堂々たる相撲で勝利を掴んだ！")
        return ("熱血チャレンジャー", "次は息を合わせてリベンジだ！")


# =========================================================================
# 6. メインゲームクラス
# =========================================================================
class TontonSumo3DGame:
    def __init__(self, use_ble: bool = False) -> None:
        self.use_ble = use_ble
        self.receiver: Optional[DualBLEReceiver] = DualBLEReceiver() if use_ble else None
        self.sound = SoundBank()
        self.renderer = Renderer3D(WINDOW_WIDTH, WINDOW_HEIGHT, fov_deg=44.0)

        # フェーズ: READY | CALIBRATING | COUNTDOWN | FIGHTING | FINISHED
        self.phase = "READY"
        self.song_time = 0.0                 # 試合中のリズム基準時計 [秒]
        self.match_elapsed = 0.0             # 試合経過時間 (0〜45秒)
        self.countdown_elapsed = 0.0
        self.calib_elapsed = 0.0
        self.finish_timer = 0.0
        self.winner: Optional[int] = None    # 1, 2, or 0 (引き分け)
        self.win_reason = ""

        # リズム管理
        self.last_beat_index = -1
        self.beat_pulse = 0.0                # 拍の瞬間に 1.0 → 0.0

        # 土俵位置 (-100: 赤土俵際 ～ +100: 青土俵際)
        self.position = 0.0
        self.display_position = 0.0

        # 土俵台の3D物理振動（バネ＋傾き）
        self.dohyo_bounce = 0.0
        self.dohyo_bounce_vel = 0.0
        self.dohyo_tilt = 0.0
        self.dohyo_tilt_vel = 0.0
        self.cam_shake = 0.0
        self.cam_zoom = 0.0
        self.anim_time = 0.0

        # チーム＆必殺技シーケンス
        self.teams: Dict[int, TeamState] = {1: TeamState(1), 2: TeamState(2)}
        if use_ble:
            for t in self.teams.values():
                t.ble_status = "scanning"
                t.ble_detail = "BLE待機中"
        self.burst: Optional[BurstSequence] = None
        self.burst_cooldown_until_beat = -1

        # 3Dエフェクト・UIバナー
        self.particles: List[Particle3D] = []
        self.shockwaves: List[Shockwave3D] = []
        self.banners: List[FloatingBanner] = []

        # キーボード応援キーの前回押下状態
        self._prev_voice_key = {1: False, 2: False}

    def start_ble(self) -> None:
        if self.receiver is not None:
            self.receiver.start()

    def stop_ble(self) -> None:
        if self.receiver is not None:
            self.receiver.stop()

    @property
    def remaining_sec(self) -> float:
        return max(0.0, MATCH_DURATION_SEC - self.match_elapsed)

    @property
    def is_climax(self) -> bool:
        return self.phase == "FIGHTING" and self.remaining_sec <= CLIMAX_REMAINING_SEC

    # ---------------------------------------------------------------------
    # フェーズ遷移
    # ---------------------------------------------------------------------
    def start_calibration(self) -> None:
        self.phase = "CALIBRATING"
        self.calib_elapsed = 0.0
        for t in self.teams.values():
            t.calib_samples_tap.clear()
            t.calib_samples_mic.clear()

    def finish_calibration(self) -> None:
        for t in self.teams.values():
            if t.calib_samples_tap:
                peak_tap = max(t.calib_samples_tap)
                t.tap_calib_peak = max(40.0, min(100.0, peak_tap))
            if t.calib_samples_mic:
                peak_mic = max(t.calib_samples_mic)
                t.mic_calib_peak = max(350.0, min(1000.0, peak_mic))
        self.phase = "READY"
        self._add_banner(WINDOW_WIDTH * 0.5, 220, "キャリブレーション完了！", COL_GREEN, 30)

    def start_match(self) -> None:
        self.phase = "COUNTDOWN"
        self.countdown_elapsed = 0.0
        self.song_time = -COUNTDOWN_BEATS * BEAT_SEC
        self.last_beat_index = -COUNTDOWN_BEATS - 1
        self.match_elapsed = 0.0
        self.finish_timer = 0.0
        self.winner = None
        self.win_reason = ""
        self.position = 0.0
        self.display_position = 0.0
        self.burst = None
        self.burst_cooldown_until_beat = -1
        self.particles.clear()
        self.shockwaves.clear()
        self.banners.clear()
        for t in self.teams.values():
            t.reset_for_match()

    def reset_to_ready(self) -> None:
        self.phase = "READY"
        self.burst = None
        self.winner = None
        self.position = 0.0
        self.display_position = 0.0
        for t in self.teams.values():
            t.reset_for_match()

    def _finish_match(self, winner: int, reason: str) -> None:
        if self.phase == "FINISHED":
            return
        self.phase = "FINISHED"
        self.winner = winner
        self.win_reason = reason
        self.finish_timer = 0.0
        self.burst = None
        self.cam_shake = 0.55
        self.sound.play("win")
        cx = (self.display_position / DOHYO_LIMIT) * 3.1
        win_col = TEAM_STYLE[winner]["primary"] if winner in (1, 2) else COL_GOLD
        self._spawn_sparks_3d(cx, 1.4, 0.0, 48, win_col)

    # ---------------------------------------------------------------------
    # 入力正規化・掛け声立ち上がり検出（叫びっぱなし対策）
    # ---------------------------------------------------------------------
    def _normalize_tap_power(self, team: TeamState, raw_power: int) -> int:
        scaled = (raw_power / max(40.0, team.tap_calib_peak)) * 100.0
        return max(10, min(TAP_POWER_CAP, int(round(scaled))))

    def _normalize_mic(self, team: TeamState, raw_mic: float) -> float:
        scaled = (raw_mic / max(350.0, team.mic_calib_peak)) * 850.0
        return max(0.0, min(MIC_LEVEL_MAX, scaled))

    def _update_voice_detector(self, team: TeamState, dt: float) -> None:
        """マイク音量の立ち上がり検出＆叫びっぱなし（疲労）判定"""
        now = self.song_time
        mic = self._normalize_mic(team, team.raw_mic_level)
        team.smooth_mic += (mic - team.smooth_mic) * min(1.0, dt * 16.0)

        if self.phase == "CALIBRATING" and team.raw_mic_level > 120.0:
            team.calib_samples_mic.append(team.raw_mic_level)

        if team.voice_flash_timer > 0.0:
            team.voice_flash_timer = max(0.0, team.voice_flash_timer - dt)

        # 叫びっぱなしから静寂へ戻ったらリセット
        if mic <= VOICE_RESET_LEVEL:
            if team.voice_active and not team.last_voice_onset_used and self.phase == "FIGHTING":
                # 掛け声を出したが叩きと合わなかった
                team.voice_missed_or_fatigued += 1
            team.voice_active = False
            team.voice_fatigued = False
            team.voice_hold_time = 0.0
            team.mic_baseline += (mic - team.mic_baseline) * min(1.0, dt * 6.0)
            return

        # まだ発声中でないときに閾値を超えたら「掛け声発生 (Onset)」
        if not team.voice_active:
            is_spike = (mic >= VOICE_ONSET_ABS) and ((mic - team.mic_baseline) >= VOICE_ONSET_DELTA or mic >= VOICE_ONSET_ABS * 1.15)
            # BLE実機時: 打撃音回り込みガード (叩き直後25msの微小ノイズ除外)
            bleed_guard = self.use_ble and (0.0 <= (now - team.last_tap_time) < VOICE_TAP_BLEED_GUARD_SEC) and (mic < VOICE_ONSET_ABS * 1.6)
            if is_spike and not bleed_guard:
                team.voice_active = True
                team.voice_hold_time = 0.0
                team.voice_fatigued = False
                self._on_voice_onset(team, now)
        else:
            # 発声継続時間カウント
            team.voice_hold_time += dt
            if team.voice_hold_time >= VOICE_HOLD_FATIGUE_SEC and not team.voice_fatigued:
                team.voice_fatigued = True
                if self.phase == "FIGHTING":
                    team.voice_missed_or_fatigued += 1
                    self._set_team_judge(team, "叫びっぱなし！息継ぎ！", COL_RED_WARN)

    def _on_voice_onset(self, team: TeamState, now: float) -> None:
        team.last_voice_onset_time = now
        team.last_voice_onset_used = False
        team.voice_flash_timer = 0.28
        if self.phase == "FIGHTING":
            team.voice_onsets_total += 1

        # 1. 必殺技 Step 3 (ドーン！) での掛け声判定
        if self.phase == "FIGHTING" and self.burst is not None and not self.burst.resolved:
            step3_time = (self.burst.start_beat + 3) * BEAT_SEC
            if abs(now - step3_time) <= GOOD_WINDOW_SEC + 0.06:
                if team.team_id == self.burst.attacker_id:
                    self.burst.step3_voice_ok = True
                    team.last_voice_onset_used = True
                    self._check_burst_step3_immediate()
                    return
                elif team.team_id == self.burst.defender_id and self.burst.guard_rest_ok:
                    self.burst.guard_voice_ok = True
                    team.last_voice_onset_used = True
                    self._check_guard_completion()
                    return

        # 2. 直前の叩きに対する「後追い掛け声」判定
        if self.phase == "FIGHTING" and team.pending_sync is not None:
            pend = team.pending_sync
            if now <= pend.expire_time:
                team.pending_sync = None
                team.last_voice_onset_used = True
                self._apply_post_sync_bonus(team, pend)

    # ---------------------------------------------------------------------
    # 叩きイベント処理（リズム判定・連打対策・ため攻撃・必殺・踏ん張り）
    # ---------------------------------------------------------------------
    def trigger_tap(self, team_id: int, raw_power: int = 55, event_song_time: Optional[float] = None) -> None:
        team = self.teams[team_id]
        now = self.song_time if event_song_time is None else event_song_time
        power = self._normalize_tap_power(team, raw_power)
        team.last_tap_time = now

        if self.phase == "CALIBRATING":
            team.calib_samples_tap.append(float(raw_power))
            self._animate_tap(team, power, is_sync=False)
            self.sound.play("tap")
            return

        # 待機・カウントダウン中は触り心地確認のためアニメ＆音のみ
        if self.phase != "FIGHTING":
            self._animate_tap(team, power, is_sync=False)
            self.sound.play("tap")
            return

        # 最近接の拍番号とズレを算出
        nearest_beat = int(round(now / BEAT_SEC))
        offset = now - nearest_beat * BEAT_SEC
        abs_offset = abs(offset)

        # 必殺技シーケンス中の専用処理
        if self.burst is not None and not self.burst.resolved:
            if self._handle_tap_during_burst(team, power, nearest_beat, abs_offset, now):
                return

        # 通常戦：1拍に1回制限（連打対策）
        prev_any_tap_beat = team.last_any_tap_beat
        team.last_any_tap_beat = nearest_beat
        if nearest_beat == team.last_consumed_beat:
            team.spam_taps += 1
            self._set_team_judge(team, "連打無効！(1拍1回)", COL_MUTED)
            self._animate_tap(team, 20, is_sync=False)
            return

        team.tap_attempts += 1

        # リズム判定
        if abs_offset <= PERFECT_WINDOW_SEC:
            grade = "PERFECT"
            rhythm_mult = RHYTHM_MULT_PERFECT
        elif abs_offset <= GOOD_WINDOW_SEC:
            grade = "GOOD"
            rhythm_mult = RHYTHM_MULT_GOOD
        else:
            grade = "OFF"
            rhythm_mult = RHYTHM_MULT_OFFBEAT

        # 拍を消費
        team.last_consumed_beat = nearest_beat

        # 強さ倍率（上限あり）
        strength_mult = TAP_POWER_MIN_MULT + (power / 100.0) * (TAP_POWER_MAX_MULT - TAP_POWER_MIN_MULT)

        # リズム外れの場合はため解除＆連続シンクロ途切れ
        if grade == "OFF":
            team.charge_ready = False
            team.sync_streak = 0
            team.record_sync_result(False)
            push = BASE_PUSH_POWER * rhythm_mult * strength_mult
            self._apply_push(team_id, push)
            self._animate_tap(team, power, is_sync=False)
            self.sound.play("tap")
            self._set_team_judge(team, f"リズム外れ +{push:.1f}", COL_MUTED)
            return

        team.rhythm_hits += 1

        # ため攻撃チェック（早叩きで拍境界を跨ぐ前でも、直前拍を休んでいれば確実にため発動）
        was_charged = team.charge_ready or (
            nearest_beat >= 1
            and prev_any_tap_beat < nearest_beat - 1
            and self.burst is None
        )
        team.charge_ready = False
        charge_mult = CHARGE_BONUS_MULT if was_charged else 1.0
        if was_charged:
            team.charged_hits += 1

        base_push = BASE_PUSH_POWER * rhythm_mult * strength_mult * charge_mult

        # 掛け声シンクロチェック（先出し or 同時）
        voice_dt = abs(now - team.last_voice_onset_time)
        has_fresh_voice = (
            (not team.last_voice_onset_used)
            and (not team.voice_fatigued)
            and (voice_dt <= VOICE_SYNC_WINDOW_SEC)
        )

        if has_fresh_voice:
            team.last_voice_onset_used = True
            team.pending_sync = None
            total_push = base_push * SYNC_BONUS_MULT
            self._apply_push(team_id, total_push)
            self._reward_sync_success(team, total_push, was_charged, grade)
            self._animate_tap(team, power, is_sync=True)
            self.sound.play("sync")
        else:
            # まずは即座に通常/ため攻撃を反映（ラグなし！）＋後追い掛け声の猶予バッファをセット
            self._apply_push(team_id, base_push)
            self._animate_tap(team, power, is_sync=False)
            self.sound.play("tap_strong" if was_charged or power >= 75 else "tap")
            team.pending_sync = PendingSyncTap(
                tap_time=now,
                expire_time=now + VOICE_POST_GRACE_SEC,
                base_push=base_push,
                was_charged=was_charged,
                rhythm_grade=grade,
            )
            tag = "ため強打!" if was_charged else ("ビタ押し!" if grade == "PERFECT" else "ドン!")
            col = COL_GOLD if was_charged else TEAM_STYLE[team_id]["light"]
            self._set_team_judge(team, f"{tag} +{base_push:.1f}", col)

    def _apply_post_sync_bonus(self, team: TeamState, pend: PendingSyncTap) -> None:
        """叩き直後の掛け声で『息ぴったり！』に昇格させる"""
        bonus_push = pend.base_push * SYNC_POST_BONUS_ADD
        total_push = pend.base_push + bonus_push
        self._apply_push(team.team_id, bonus_push)
        self._reward_sync_success(team, total_push, pend.was_charged, pend.rhythm_grade)
        self.sound.play("sync")

    def _reward_sync_success(self, team: TeamState, total_push: float, was_charged: bool, grade: str) -> None:
        team.sync_successes += 1
        team.sync_streak += 1
        team.max_sync_streak = max(team.max_sync_streak, team.sync_streak)
        team.record_sync_result(True)

        gain = BURST_GAUGE_GAIN_CLIMAX if self.is_climax else BURST_GAUGE_GAIN_NORMAL
        team.burst_gauge = min(BURST_REQUIRED_GAUGE, team.burst_gauge + gain)

        cx = (self.display_position / DOHYO_LIMIT) * 3.1
        self._spawn_shockwave_3d(cx, 0.35, 0.0, 2.8, COL_GOLD)
        self._spawn_sparks_3d(cx, 1.3, 0.0, 18, COL_GOLD)
        self.cam_shake = max(self.cam_shake, 0.24 if was_charged else 0.16)

        prefix = "ため息ぴったり!!" if was_charged else "息ぴったり!!"
        self._set_team_judge(team, f"{prefix} {team.sync_streak}連 +{total_push:.1f}", COL_GOLD)

        # 必殺ゲージ満タン → シーケンス予約（排他ロック中なら待機）
        self._try_start_burst_for(team.team_id)

    def _try_start_burst_for(self, team_id: int) -> None:
        if self.phase != "FIGHTING" or self.burst is not None:
            return
        team = self.teams[team_id]
        if team.burst_gauge < BURST_REQUIRED_GAUGE - 1e-6:
            return
        current_beat = max(0, int(math.floor(self.song_time / BEAT_SEC)))
        if current_beat < self.burst_cooldown_until_beat:
            return

        # 2拍後から「ドン・ドン・休み・ドーン！」を開始（1拍以上の予告時間）
        start_beat = current_beat + 2
        defender_id = 2 if team_id == 1 else 1
        self.burst = BurstSequence(
            attacker_id=team_id,
            defender_id=defender_id,
            start_beat=start_beat,
        )
        self.teams[1].pending_sync = None
        self.teams[2].pending_sync = None
        self.teams[1].charge_ready = False
        self.teams[2].charge_ready = False
        self.sound.play("burst_cue")
        self._add_banner(
            WINDOW_WIDTH * 0.5,
            195,
            f"{TEAM_STYLE[team_id]['short']} どすこいバースト予告!!",
            COL_GOLD,
            34,
        )

    def _handle_tap_during_burst(
        self,
        team: TeamState,
        power: int,
        nearest_beat: int,
        abs_offset: float,
        now: float,
    ) -> bool:
        """必殺技シーケンス中のタップ処理。シーケンスで消費したら True を返す"""
        assert self.burst is not None
        b = self.burst
        step = nearest_beat - b.start_beat

        # まだ予告期間（step < 0）なら通常戦の余韻を許さない（暴発防止）
        if step < 0:
            if team.team_id == b.attacker_id:
                self._set_team_judge(team, "待って！合図から！", COL_ORANGE)
                return True
            return False

        # --- 攻撃側（どすこいバースト演奏中） ---
        if team.team_id == b.attacker_id:
            if step in (0, 1):
                if b.step_status[step] == "pending":
                    if abs_offset <= GOOD_WINDOW_SEC:
                        b.step_status[step] = "ok"
                        self._animate_tap(team, 85, is_sync=True)
                        self.sound.play("tap_strong")
                        self._set_team_judge(team, f"ドン！ ({step + 1}/2)", COL_GOLD)
                    else:
                        self._fail_burst("リズムズレ！バースト不発！")
                else:
                    # 同じ拍に余計に連打した → 不発
                    self._fail_burst("余計に叩いた！バースト不発！")
                return True

            if step == 2:
                # 「休み」拍で叩いたら即不発！
                self._fail_burst("休みで叩いた！バースト不発！")
                return True

            if step == 3:
                if b.step_status[3] == "pending":
                    if abs_offset <= GOOD_WINDOW_SEC + 0.04:
                        b.step3_tap_ok = True
                        b.step3_tap_power = power
                        b.step_status[3] = "ok"
                        # 既に新鮮な掛け声が出ていれば即OK
                        if (
                            (not team.last_voice_onset_used)
                            and (not team.voice_fatigued)
                            and abs(now - team.last_voice_onset_time) <= VOICE_SYNC_WINDOW_SEC + 0.05
                        ):
                            team.last_voice_onset_used = True
                            b.step3_voice_ok = True
                        self._animate_tap(team, 100, is_sync=True)
                        self.sound.play("tap_strong")
                        self._check_burst_step3_immediate()
                    else:
                        self._fail_burst("フィニッシュズレ！不発！")
                return True
            return True

        # --- 防御側（踏ん張り駆け引き） ---
        if team.team_id == b.defender_id:
            if step in (0, 1):
                # Step 0〜1 は通常通り抵抗可能
                return False
            if step == 2:
                # 踏ん張りには Step 2 を休む必要がある
                b.guard_rest_ok = False
                self._set_team_judge(team, "休めず！踏ん張り失敗！", COL_RED_WARN)
                self._animate_tap(team, power, is_sync=False)
                return True
            if step == 3:
                # Step 3: 1拍休んで + 弱く叩く + 短発声 → 踏ん張り成功！
                if not b.guard_rest_ok:
                    self._set_team_judge(team, "構え未完了！", COL_RED_WARN)
                    return True
                if power > TAP_POWER_WEAK_MAX:
                    b.guard_rest_ok = False
                    self._set_team_judge(team, "強すぎ！弱く叩いて！", COL_RED_WARN)
                    return True
                if abs_offset <= GOOD_WINDOW_SEC + 0.05:
                    b.guard_tap_ok = True
                    team.crouch_guard = 0.65
                    if (
                        (not team.last_voice_onset_used)
                        and (not team.voice_fatigued)
                        and abs(now - team.last_voice_onset_time) <= VOICE_SYNC_WINDOW_SEC + 0.05
                    ):
                        team.last_voice_onset_used = True
                        b.guard_voice_ok = True
                    self._check_guard_completion()
                return True
            return True

        return False

    def _check_guard_completion(self) -> None:
        if self.burst is None or self.burst.resolved:
            return
        b = self.burst
        if b.guard_rest_ok and b.guard_tap_ok and b.guard_voice_ok and not b.guard_succeeded:
            b.guard_succeeded = True
            defender = self.teams[b.defender_id]
            defender.guard_successes += 1
            defender.crouch_guard = 1.0
            self.sound.play("guard")
            self._set_team_judge(defender, "踏ん張り成功!! 65%軽減!", COL_CYAN)
            cx = (self.display_position / DOHYO_LIMIT) * 3.1
            self._spawn_shockwave_3d(cx, 0.9, 0.0, 2.4, COL_CYAN)
            self._check_burst_step3_immediate()

    def _check_burst_step3_immediate(self) -> None:
        """攻撃側の Step 3 の叩き＆声が両方揃ったら即演出・ただし防御の踏ん張り受付のため締切まで待つか判定"""
        # 防御側にも Step 3 のタイミング猶予を公平に与えるため、
        # 解決自体は _update_burst_sequence の締切タイミング（または防御も確定時）に行う。
        if self.burst is None or self.burst.resolved:
            return
        b = self.burst
        if b.step3_tap_ok and b.step3_voice_ok and (b.guard_succeeded or not b.guard_rest_ok):
            self._resolve_burst_step3()

    def _fail_burst(self, reason: str) -> None:
        if self.burst is None or self.burst.resolved:
            return
        b = self.burst
        b.resolved = True
        attacker = self.teams[b.attacker_id]
        attacker.burst_gauge = 0.0
        attacker.sync_streak = 0
        self.sound.play("burst_fail")
        self._set_team_judge(attacker, reason, COL_RED_WARN)
        self._add_banner(WINDOW_WIDTH * 0.5, 200, reason, COL_RED_WARN, 30)
        current_beat = max(0, int(math.floor(self.song_time / BEAT_SEC)))
        self.burst_cooldown_until_beat = current_beat + 2
        self.burst = None

    def _resolve_burst_step3(self) -> None:
        if self.burst is None or self.burst.resolved:
            return
        b = self.burst
        b.resolved = True
        attacker = self.teams[b.attacker_id]
        defender = self.teams[b.defender_id]
        attacker.burst_gauge = 0.0
        attacker.sync_streak = 0

        cx = (self.display_position / DOHYO_LIMIT) * 3.1
        if b.step3_tap_ok and b.step3_voice_ok:
            # 必殺技大成功！
            attacker.burst_successes += 1
            push = BURST_BASE_PUSH
            if b.guard_succeeded:
                push *= (1.0 - GUARD_DAMAGE_REDUCTION)
                msg = f"どすこいバースト！(踏ん張り軽減 +{push:.1f})"
                banner_col = COL_CYAN
            else:
                msg = f"どすこいバースト炸裂!! +{push:.1f}"
                banner_col = COL_GOLD
            self._apply_push(b.attacker_id, push)
            defender.hurt_recoil = 1.0 if not b.guard_succeeded else 0.35
            self.cam_shake = 0.52 if not b.guard_succeeded else 0.25
            self.dohyo_bounce_vel += 9.5
            self.sound.play("burst_hit")
            self._spawn_shockwave_3d(cx, 0.6, 0.0, 4.6, banner_col)
            self._spawn_sparks_3d(cx, 1.5, 0.0, 38, banner_col)
            self._add_banner(WINDOW_WIDTH * 0.5, 190, msg, banner_col, 34)
        elif b.step3_tap_ok:
            # 最後だけ掛け声ズレ → 普通の強攻撃
            push = BURST_NO_VOICE_PUSH * (0.5 if b.guard_succeeded else 1.0)
            self._apply_push(b.attacker_id, push)
            self.cam_shake = 0.22
            self.sound.play("tap_strong")
            msg = f"掛け声ズレ！強攻撃どまり +{push:.1f}"
            self._add_banner(WINDOW_WIDTH * 0.5, 195, msg, COL_ORANGE, 28)
        else:
            self.sound.play("burst_fail")
            self._add_banner(WINDOW_WIDTH * 0.5, 195, "フィニッシュ失敗！不発！", COL_RED_WARN, 28)

        current_beat = max(0, int(math.floor(self.song_time / BEAT_SEC)))
        self.burst_cooldown_until_beat = current_beat + 2
        self.burst = None

        # 防御側もゲージ満タンで待機していたら予約チェック
        if self.phase == "FIGHTING":
            self._try_start_burst_for(b.defender_id)

    def _update_burst_sequence(self) -> None:
        if self.burst is None or self.burst.resolved:
            return
        b = self.burst
        t = self.song_time

        # Step 0 / 1 の締切チェック
        for s in (0, 1):
            deadline = (b.start_beat + s) * BEAT_SEC + GOOD_WINDOW_SEC
            if t > deadline and b.step_status[s] == "pending":
                self._fail_burst(f"Step{s + 1} 空振り！バースト不発！")
                return

        # Step 2 (休み) の通過チェック
        step2_deadline = (b.start_beat + 2) * BEAT_SEC + GOOD_WINDOW_SEC
        if t > step2_deadline and b.step_status[2] == "pending":
            b.step_status[2] = "ok"
            if b.guard_rest_ok:
                self._set_team_judge(self.teams[b.defender_id], "今！弱ドン＋短声！", COL_CYAN)

        # Step 3 (ドーン！) の締切チェック
        step3_deadline = (b.start_beat + 3) * BEAT_SEC + GOOD_WINDOW_SEC + 0.05
        if t > step3_deadline:
            self._resolve_burst_step3()

    # ---------------------------------------------------------------------
    # 押し出し・アニメーション・3Dエフェクト
    # ---------------------------------------------------------------------
    def _apply_push(self, team_id: int, amount: float) -> None:
        direction = 1.0 if team_id == 1 else -1.0
        self.position = max(-DOHYO_LIMIT, min(DOHYO_LIMIT, self.position + direction * amount))
        self.dohyo_tilt_vel += direction * min(4.5, amount * 0.16)

        if self.position >= DOHYO_LIMIT:
            self._finish_match(1, "土俵外へ押し出し勝利！")
        elif self.position <= -DOHYO_LIMIT:
            self._finish_match(2, "土俵外へ押し出し勝利！")

    def _animate_tap(self, team: TeamState, power: int, is_sync: bool) -> None:
        team.hop_timer = 0.22
        team.hop_power = (0.65 + 0.55 * (power / 100.0)) * (1.28 if is_sync else 1.0)
        team.lunge = min(1.0, team.lunge + 0.65)
        team.arm_punch = 1.0
        self.dohyo_bounce_vel = min(self.dohyo_bounce_vel + 4.8 * team.hop_power, 11.0)

    def _set_team_judge(self, team: TeamState, text: str, color: ColorRGB) -> None:
        team.last_judge_text = text
        team.last_judge_color = color
        team.last_judge_timer = 1.05

    def _add_banner(self, x: float, y: float, text: str, color: ColorRGB, size: int = 28) -> None:
        self.banners.append(FloatingBanner(x, y, -26.0, text, color, size, 1.35, 1.35))

    def _spawn_sparks_3d(self, x: float, y: float, z: float, count: int, color: ColorRGB) -> None:
        for _ in range(count):
            ang = random.uniform(0.0, math.tau)
            spd = random.uniform(1.8, 5.4)
            self.particles.append(
                Particle3D(
                    x=x,
                    y=y,
                    z=z,
                    vx=math.cos(ang) * spd,
                    vy=random.uniform(2.0, 6.2),
                    vz=math.sin(ang) * spd,
                    color=color if random.random() < 0.7 else COL_GOLD,
                    radius=random.uniform(0.06, 0.15),
                    life=random.uniform(0.30, 0.65),
                    max_life=0.65,
                )
            )

    def _spawn_shockwave_3d(self, x: float, y: float, z: float, max_r: float, color: ColorRGB) -> None:
        self.shockwaves.append(Shockwave3D(x, y, z, 0.3, max_r, color, 0.34, 0.34))

    # ---------------------------------------------------------------------
    # BLEポーリング＆キーボードモック更新
    # ---------------------------------------------------------------------
    def _poll_ble(self) -> None:
        if self.receiver is None:
            return
        while not self.receiver.status_queue.empty():
            ev = self.receiver.status_queue.get_nowait()
            t = self.teams[ev.team_id]
            t.ble_status = ev.status
            t.ble_detail = ev.detail
            if ev.status in ("disconnected", "error"):
                t.last_ble_tap_count = None
                t.arduino_clock_offset = None

        while not self.receiver.packet_queue.empty():
            pkt = self.receiver.packet_queue.get_nowait()
            t = self.teams[pkt.team_id]
            t.raw_mic_level = max(0.0, min(MIC_LEVEL_MAX, pkt.mic_level))

            # Arduino送信時刻(任意4列目)があれば遅延補正
            event_time = self.song_time
            if pkt.arduino_ms is not None:
                ard_sec = pkt.arduino_ms / 1000.0
                est_offset = pkt.received_at - ard_sec
                if t.arduino_clock_offset is None:
                    t.arduino_clock_offset = est_offset
                else:
                    # 最小遅延方向へゆっくり追従
                    t.arduino_clock_offset = min(t.arduino_clock_offset + 0.002, est_offset)
                latency = max(0.0, min(0.12, pkt.received_at - (ard_sec + t.arduino_clock_offset)))
                event_time = self.song_time - latency

            if t.last_ble_tap_count is None or pkt.tap_count < t.last_ble_tap_count:
                t.last_ble_tap_count = pkt.tap_count
            else:
                delta = pkt.tap_count - t.last_ble_tap_count
                t.last_ble_tap_count = pkt.tap_count
                if delta > 0:
                    self.trigger_tap(pkt.team_id, raw_power=pkt.tap_power, event_song_time=event_time)

    def _update_mock_voice(self, dt: float, keys: pygame.key.ScancodeWrapper) -> None:
        if self.use_ble:
            return
        key_map = {1: pygame.K_w, 2: pygame.K_o}
        for tid, kcode in key_map.items():
            t = self.teams[tid]
            pressed = bool(keys[kcode])
            if pressed:
                # 押している間は大きな掛け声（押しっぱなしにすると叫びっぱなし警告が出る！）
                t.raw_mic_level = min(MIC_LEVEL_MAX, max(760.0, t.raw_mic_level + 1600.0 * dt))
            else:
                t.raw_mic_level = max(35.0, t.raw_mic_level - 5500.0 * dt)
            self._prev_voice_key[tid] = pressed

    # ---------------------------------------------------------------------
    # メイン更新＆イベント処理
    # ---------------------------------------------------------------------
    def handle_event(self, event: pygame.event.Event) -> bool:
        if event.type == pygame.QUIT:
            return False
        if event.type == pygame.KEYDOWN:
            k = event.key
            if k == pygame.K_ESCAPE:
                return False
            if k == pygame.K_m:
                self.sound.muted = not self.sound.muted
            elif k == pygame.K_r:
                self.reset_to_ready()
            elif k == pygame.K_c and self.phase in ("READY", "FINISHED"):
                self.start_calibration()
            elif k == pygame.K_SPACE:
                if self.phase in ("READY", "FINISHED"):
                    self.start_match()
                elif self.phase == "CALIBRATING":
                    self.finish_calibration()
            # Team 1 (赤) 弱/中/強
            elif k == pygame.K_s:
                self.trigger_tap(1, raw_power=32)
            elif k in (pygame.K_a, pygame.K_f):
                self.trigger_tap(1, raw_power=62)
            elif k == pygame.K_d:
                self.trigger_tap(1, raw_power=95)
            # Team 2 (青) 弱/中/強
            elif k == pygame.K_k:
                self.trigger_tap(2, raw_power=32)
            elif k == pygame.K_l:
                self.trigger_tap(2, raw_power=62)
            elif k == pygame.K_j:
                self.trigger_tap(2, raw_power=95)
        return True

    def _on_new_beat(self, beat_idx: int) -> None:
        self.beat_pulse = 1.0
        if self.phase == "COUNTDOWN":
            self.sound.play("beat_strong" if beat_idx == 0 else "beat_weak")
            return
        if self.phase != "FIGHTING":
            return

        # メトロノーム音（4拍ごとに強拍）
        if self.burst is not None and beat_idx >= self.burst.start_beat:
            step = beat_idx - self.burst.start_beat
            if step in (0, 1, 3):
                self.sound.play("burst_cue")
            else:
                self.sound.play("beat_weak")
        else:
            self.sound.play("beat_strong" if (beat_idx % 4 == 0) else "beat_weak")

        # ゲージ満タン待機中のチームがいれば必殺開始チェック
        if self.burst is None:
            for tid in (1, 2):
                self._try_start_burst_for(tid)

    def update(self, dt: float) -> None:
        dt = min(0.05, max(0.001, dt))
        self.anim_time += dt
        self._poll_ble()
        keys = pygame.key.get_pressed()
        self._update_mock_voice(dt, keys)

        # フェーズ進行
        if self.phase == "CALIBRATING":
            self.calib_elapsed += dt
            for t in self.teams.values():
                self._update_voice_detector(t, dt)
            if self.calib_elapsed >= CALIBRATION_DURATION_SEC:
                self.finish_calibration()

        elif self.phase == "COUNTDOWN":
            self.countdown_elapsed += dt
            self.song_time += dt
            beat_idx = int(math.floor(self.song_time / BEAT_SEC))
            if beat_idx > self.last_beat_index:
                self.last_beat_index = beat_idx
                self._on_new_beat(beat_idx)
            for t in self.teams.values():
                self._update_voice_detector(t, dt)
            if self.song_time >= 0.0:
                self.phase = "FIGHTING"
                self.song_time = 0.0
                self.last_beat_index = 0
                self.beat_pulse = 1.0
                self.cam_shake = 0.22
                self.sound.play("tap_strong")
                self._add_banner(WINDOW_WIDTH * 0.5, 210, "はっけよい、のこった!!", COL_GOLD, 42)

        elif self.phase == "FIGHTING":
            self.song_time += dt
            self.match_elapsed += dt

            beat_idx = int(math.floor(self.song_time / BEAT_SEC))
            if beat_idx > self.last_beat_index:
                self.last_beat_index = beat_idx
                self._on_new_beat(beat_idx)

            # 「1拍休み」の受付窓が閉じた瞬間に金色オーラ点灯（次の拍の早叩き前にも見える！）
            if self.burst is None and beat_idx >= 0:
                if self.song_time > beat_idx * BEAT_SEC + GOOD_WINDOW_SEC:
                    for t in self.teams.values():
                        if t.last_any_tap_beat < beat_idx and not t.charge_ready:
                            t.charge_ready = True
                            self.sound.play("charge")

            for t in self.teams.values():
                self._update_voice_detector(t, dt)
                # 後追い掛け声の期限切れ処理
                if t.pending_sync is not None and self.song_time > t.pending_sync.expire_time:
                    t.pending_sync = None
                    t.sync_streak = 0
                    t.record_sync_result(False)

            self._update_burst_sequence()

            # 45秒タイムアップ判定（必殺シーケンス中は決着まで延長してバグ防止！）
            if self.match_elapsed >= MATCH_DURATION_SEC and self.burst is None:
                if self.position > 0.5:
                    self._finish_match(1, "時間切れ判定！赤チーム優勢勝ち！")
                elif self.position < -0.5:
                    self._finish_match(2, "時間切れ判定！青チーム優勢勝ち！")
                else:
                    # 完全同点時はシンクロ率勝負
                    p1, p2 = self.teams[1].overall_sync_pct, self.teams[2].overall_sync_pct
                    if p1 > p2:
                        self._finish_match(1, f"同点シンクロ率判定！({p1}% vs {p2}%)")
                    elif p2 > p1:
                        self._finish_match(2, f"同点シンクロ率判定！({p2}% vs {p1}%)")
                    else:
                        self._finish_match(0, "時間切れ・完全引き分け！")

        elif self.phase == "FINISHED":
            self.finish_timer += dt
            for t in self.teams.values():
                self._update_voice_detector(t, dt)
        else:
            for t in self.teams.values():
                self._update_voice_detector(t, dt)

        # 物理・演出補間
        self.beat_pulse = max(0.0, self.beat_pulse - dt * 4.5)
        self.display_position += (self.position - self.display_position) * min(1.0, dt * 11.0)

        # 土俵の3Dバネ振動
        accel = -240.0 * self.dohyo_bounce - 16.0 * self.dohyo_bounce_vel
        self.dohyo_bounce_vel += accel * dt
        self.dohyo_bounce = max(-0.45, min(0.55, self.dohyo_bounce + self.dohyo_bounce_vel * dt))

        tilt_acc = -95.0 * self.dohyo_tilt - 11.0 * self.dohyo_tilt_vel
        self.dohyo_tilt_vel += tilt_acc * dt
        self.dohyo_tilt = max(-0.14, min(0.14, self.dohyo_tilt + self.dohyo_tilt_vel * dt))

        self.cam_shake = max(0.0, self.cam_shake - dt * 1.45)
        target_zoom = 1.6 if self.burst is not None else (0.7 if self.is_climax else 0.0)
        self.cam_zoom += (target_zoom - self.cam_zoom) * min(1.0, dt * 5.0)

        for t in self.teams.values():
            t.hop_timer = max(0.0, t.hop_timer - dt)
            t.lunge = max(0.0, t.lunge - dt * 4.2)
            t.arm_punch = max(0.0, t.arm_punch - dt * 5.5)
            t.crouch_guard = max(0.0, t.crouch_guard - dt * 1.8)
            t.hurt_recoil = max(0.0, t.hurt_recoil - dt * 2.6)
            t.last_judge_timer = max(0.0, t.last_judge_timer - dt)

        # 3Dパーティクル・衝撃波・バナー更新
        for p in self.particles:
            p.x += p.vx * dt
            p.y += p.vy * dt
            p.z += p.vz * dt
            p.vy -= 12.5 * dt
            p.life -= dt
        self.particles = [p for p in self.particles if p.life > 0.0]

        for sw in self.shockwaves:
            sw.life -= dt
            prog = 1.0 - max(0.0, sw.life / sw.max_life)
            sw.radius = 0.3 + (sw.max_radius - 0.3) * prog
        self.shockwaves = [sw for sw in self.shockwaves if sw.life > 0.0]

        for bn in self.banners:
            bn.y += bn.vy * dt
            bn.vy *= 0.94
            bn.life -= dt
        self.banners = [bn for bn in self.banners if bn.life > 0.0]

    # =========================================================================
    # 7. 3Dシーン構築＆描画
    # =========================================================================
    def _build_3d_scene(self) -> None:
        r = self.renderer
        r.begin_frame()

        # ダイナミック3Dカメラ（試合展開に追従＋勝利時は軽くオービット）
        clash_x = (self.display_position / DOHYO_LIMIT) * 3.1
        orbit = math.sin(self.finish_timer * 1.1) * 2.2 if self.phase == "FINISHED" else math.sin(self.anim_time * 0.45) * 0.45
        sx = random.uniform(-self.cam_shake, self.cam_shake) if self.cam_shake > 0.01 else 0.0
        sy = random.uniform(-self.cam_shake, self.cam_shake) if self.cam_shake > 0.01 else 0.0

        cam_pos = (
            clash_x * 0.45 + orbit + sx,
            5.4 - self.cam_zoom * 0.45 + sy,
            11.8 - self.cam_zoom * 1.35,
        )
        cam_target = (clash_x * 0.55, 1.05, 0.0)
        r.set_camera(cam_pos, cam_target)

        # 1. 木製トントン相撲台 + 3D土俵
        by = -self.dohyo_bounce * 0.35
        tilt = (0.0, 0.0, self.dohyo_tilt)
        # 大きな木製台座
        r.add_box((0.0, -0.85 + by, 0.0), (10.2, 1.2, 6.8), (146, 98, 56), rot=tilt, outline=(88, 54, 28))
        # 土俵の盛り土（角丸風八角柱ベース）
        r.add_box((0.0, -0.08 + by, 0.0), (8.8, 0.42, 5.8), (192, 152, 96), rot=tilt, outline=(126, 94, 52))
        # 円形の土俵砂
        r.add_cylinder(
            (0.0, 0.16 + by, 0.0),
            radius_top=3.75,
            radius_bot=3.95,
            height=0.14,
            segments=24,
            color=(184, 146, 86),
            top_color=(230, 202, 148),
            rot=tilt,
            outline=(152, 118, 66),
        )
        # 立体的な俵リング（土俵の境界）
        ring_col = (240, 178, 72) if self.is_climax else (194, 150, 74)
        r.add_ring_3d((0.0, 0.27 + by, 0.0), 3.62, ring_col, segments=32, width=6, z_bias=-0.12)
        r.add_ring_3d((0.0, 0.28 + by, 0.0), 3.74, (130, 96, 42), segments=32, width=3, z_bias=-0.10)

        # 仕切り線（白線2本）
        for ox in (-0.42, 0.42):
            r.add_line((ox, 0.28 + by, -0.75), (ox, 0.28 + by, 0.75), (250, 248, 240), width=4, z_bias=-0.15)
        # 左右の土俵際ライン（赤・青）
        r.add_line((-3.25, 0.28 + by, -1.1), (-3.25, 0.28 + by, 1.1), TEAM_STYLE[1]["primary"], width=4, z_bias=-0.15)
        r.add_line((3.25, 0.28 + by, -1.1), (3.25, 0.28 + by, 1.1), TEAM_STYLE[2]["primary"], width=4, z_bias=-0.15)

        # 4隅の土俵柱＆色房（東・西の雰囲気演出）
        pillar_coords = [(-4.4, -2.7, TEAM_STYLE[1]["primary"]), (4.4, -2.7, TEAM_STYLE[2]["primary"]),
                         (-4.4, 2.7, (238, 238, 238)), (4.4, 2.7, (44, 48, 60))]
        for px, pz, tassel_col in pillar_coords:
            r.add_box((px, 1.2 + by, pz), (0.28, 3.2, 0.28), (112, 72, 42), outline=(66, 40, 22))
            r.add_box((px, 2.75 + by, pz), (0.42, 0.22, 0.42), tassel_col, outline=(40, 40, 48))

        # 拍に合わせて土俵外周に光るリズムリング
        if self.beat_pulse > 0.05:
            pulse_r = 3.85 + (1.0 - self.beat_pulse) * 0.9
            pcol = COL_ORANGE if self.is_climax else COL_GOLD
            r.add_ring_3d((0.0, 0.22 + by, 0.0), pulse_r, pcol, segments=28, width=2, z_bias=-0.05)

        # 2. 3D力士2体の配置とアニメーション
        sep = 1.25 if self.phase in ("READY", "COUNTDOWN", "CALIBRATING") else 0.86
        p1_x = clash_x - sep + self.teams[1].lunge * 0.24 - self.teams[1].hurt_recoil * 0.45
        p2_x = clash_x + sep - self.teams[2].lunge * 0.24 + self.teams[2].hurt_recoil * 0.45

        p1_fall = 0.0
        p2_fall = 0.0
        if self.phase == "FINISHED":
            fp = min(1.0, self.finish_timer * 1.9)
            if self.winner == 1:
                p2_x += fp * 2.6
                p2_fall = fp
            elif self.winner == 2:
                p1_x -= fp * 2.6
                p1_fall = fp

        self._add_rikishi_3d(1, p1_x, 0.24 + by, 0.0, facing=1, fall=p1_fall)
        self._add_rikishi_3d(2, p2_x, 0.24 + by, 0.0, facing=-1, fall=p2_fall)

        # 3. 3D衝撃波＆パーティクル
        for sw in self.shockwaves:
            r.add_ring_3d((sw.x, sw.y, sw.z), sw.radius, sw.color, segments=24, width=4, z_bias=-0.2)
        for p in self.particles:
            r.add_sphere_dot((p.x, p.y, p.z), p.radius, p.color, z_bias=-0.22)

    def _add_rikishi_3d(
        self,
        team_id: int,
        x: float,
        ground_y: float,
        z: float,
        facing: int,
        fall: float = 0.0,
    ) -> None:
        r = self.renderer
        t = self.teams[team_id]
        st = TEAM_STYLE[team_id]

        # 跳ね上がり・拍バウンド・吹き飛び計算
        hop_y = 0.0
        if t.hop_timer > 0.0:
            hop_y = math.sin((t.hop_timer / 0.22) * math.pi) * 0.58 * t.hop_power
        idle_bob = self.beat_pulse * 0.08 if self.phase == "FIGHTING" else math.sin(self.anim_time * 3.0 + team_id) * 0.03
        crouch_drop = t.crouch_guard * 0.26

        # 決着時の吹き飛び放物線＋回転
        fall_y = 0.0
        fall_rot_z = 0.0
        if fall > 0.0:
            fall_y = math.sin(fall * math.pi) * 1.4 - (fall * fall) * 1.9
            fall_rot_z = -facing * fall * 1.85

        # 勝者の勝ち名乗りバンザイ
        is_winner_pose = (self.phase == "FINISHED" and self.winner == team_id)
        if is_winner_pose:
            hop_y += abs(math.sin(self.finish_timer * 6.5)) * 0.35

        # 必殺技発動中の巨大化スケール
        is_burst_atk = (self.burst is not None and self.burst.attacker_id == team_id)
        scale = 1.12 if is_burst_atk else 1.0

        base_y = ground_y + hop_y + idle_bob - crouch_drop + fall_y
        lean = facing * (-0.18 - t.lunge * 0.24 + t.hurt_recoil * 0.32) + fall_rot_z
        body_rot = (0.0, 0.0, lean)

        # 足元のオーラ（ため完了＝金 / 掛け声中＝シアン / 必殺準備＝炎オレンジ）
        if fall <= 0.01:
            if is_burst_atk:
                r.add_ring_3d((x, ground_y + 0.06, z), 0.98 + math.sin(self.anim_time * 14) * 0.1, COL_ORANGE, 18, 4)
            elif t.charge_ready:
                r.add_ring_3d((x, ground_y + 0.06, z), 0.85 + math.sin(self.anim_time * 10) * 0.08, COL_GOLD, 16, 4)
            if t.voice_flash_timer > 0.0:
                r.add_ring_3d((x, ground_y + 0.10, z), 1.08, COL_CYAN, 16, 3)

        # 1. 両脚（四股立ち風）
        leg_h = 0.56 * scale
        for side_z in (-0.30 * scale, 0.30 * scale):
            lx = x - facing * 0.12 * scale
            r.add_box(
                (lx, base_y + leg_h * 0.5, z + side_z),
                (0.32 * scale, leg_h, 0.28 * scale),
                st["skin"],
                rot=(0.0, 0.0, fall_rot_z),
                outline=(120, 82, 58),
            )

        # 2. まわし（腰回り）
        waist_y = base_y + (0.64 * scale)
        r.add_cylinder(
            (x, waist_y, z),
            radius_top=0.58 * scale,
            radius_bot=0.60 * scale,
            height=0.38 * scale,
            segments=10,
            color=st["mawashi"],
            rot=body_rot,
            outline=st["dark"],
        )

        # 3. どっしりした胴体（お相撲さん体格）
        torso_y = base_y + (1.24 * scale)
        r.add_cylinder(
            (x + facing * 0.06 * scale, torso_y, z),
            radius_top=0.50 * scale,
            radius_bot=0.62 * scale,
            height=0.92 * scale,
            segments=10,
            color=st["skin"],
            rot=body_rot,
            outline=(135, 92, 66),
        )

        # 4. 両腕（張り手・押し出し／勝利バンザイ／踏ん張り構え）
        arm_reach = (0.48 + t.arm_punch * 0.42) * scale
        for idx, side_z in enumerate((-0.56 * scale, 0.56 * scale)):
            if is_winner_pose:
                ax = x + facing * 0.15
                ay = torso_y + 0.62 * scale
                arot = (0.0, 0.0, facing * -0.45)
            elif t.crouch_guard > 0.1:
                ax = x + facing * 0.42 * scale
                ay = torso_y - 0.10 * scale
                arot = (0.0, 0.0, 0.0)
            else:
                punch_alt = arm_reach if (idx == 0 or t.arm_punch > 0.3) else arm_reach * 0.72
                ax = x + facing * punch_alt
                ay = torso_y + (0.14 if idx == 0 else -0.02) * scale
                arot = (0.0, 0.0, lean * 0.5)
            r.add_box(
                (ax, ay, z + side_z),
                (0.58 * scale, 0.24 * scale, 0.24 * scale),
                st["skin"],
                rot=arot,
                outline=(130, 88, 62),
            )

        # 5. 頭部＋ちょんまげ＋ハチマキ（チームカラー）
        head_x = x + facing * (0.14 + t.lunge * 0.08) * scale
        head_y = base_y + 1.94 * scale
        r.add_cylinder(
            (head_x, head_y, z),
            radius_top=0.34 * scale,
            radius_bot=0.37 * scale,
            height=0.52 * scale,
            segments=10,
            color=st["skin"],
            top_color=(32, 30, 36),
            rot=body_rot,
            outline=(110, 74, 52),
        )
        # チームカラーの鉢巻バンド
        r.add_cylinder(
            (head_x, head_y + 0.12 * scale, z),
            radius_top=0.36 * scale,
            radius_bot=0.36 * scale,
            height=0.11 * scale,
            segments=10,
            color=st["primary"],
            rot=body_rot,
        )
        # ちょんまげ（大銀杏）
        r.add_box(
            (head_x + facing * 0.08 * scale, head_y + 0.34 * scale, z),
            (0.26 * scale, 0.14 * scale, 0.16 * scale),
            (28, 26, 32),
            rot=body_rot,
        )
        # 力士の表情（目・頬の赤み・口）を顔の正面側(+Z寄り＆相手側)に配置
        face_x = head_x + facing * 0.27 * scale
        for ez in (-0.11 * scale, 0.11 * scale):
            r.add_sphere_dot((face_x, head_y + 0.03 * scale, z + ez + 0.06), 0.045 * scale, (26, 22, 24), z_bias=-0.18)
        r.add_sphere_dot((face_x + facing * 0.02, head_y - 0.10 * scale, z + 0.08), 0.055 * scale, (190, 82, 76), z_bias=-0.18)

        # 踏ん張り成功シールド（3D半透明枠表現）
        if t.crouch_guard > 0.25:
            sx = x + facing * 0.85
            r.add_line((sx, base_y + 0.2, z - 0.8), (sx, base_y + 2.1, z - 0.8), COL_CYAN, 4, -0.25)
            r.add_line((sx, base_y + 0.2, z + 0.8), (sx, base_y + 2.1, z + 0.8), COL_CYAN, 4, -0.25)
            r.add_line((sx, base_y + 2.1, z - 0.8), (sx, base_y + 2.1, z + 0.8), COL_CYAN, 4, -0.25)
            r.add_line((sx, base_y + 0.2, z - 0.8), (sx, base_y + 0.2, z + 0.8), COL_CYAN, 4, -0.25)

    # =========================================================================
    # 8. HUD・リズムバー・結果画面描画
    # =========================================================================
    def draw(self, screen: pygame.Surface) -> None:
        # グラデーション背景（大一番中は熱く赤みがかる）
        top_c = (44, 18, 28) if self.is_climax else COL_BG_TOP
        bot_c = (68, 28, 38) if self.is_climax else COL_BG_BOT
        for y in range(0, WINDOW_HEIGHT, 8):
            frac = y / WINDOW_HEIGHT
            c = (
                int(top_c[0] + (bot_c[0] - top_c[0]) * frac),
                int(top_c[1] + (bot_c[1] - top_c[1]) * frac),
                int(top_c[2] + (bot_c[2] - top_c[2]) * frac),
            )
            pygame.draw.rect(screen, c, (0, y, WINDOW_WIDTH, 8))

        # 3Dシーン描画
        self._build_3d_scene()
        self.renderer.flush(screen)

        # 2D HUDレイヤー
        self._draw_top_hud(screen)
        self._draw_team_judge_popups(screen)
        self._draw_rhythm_bar(screen)
        self._draw_bottom_panels(screen)
        self._draw_banners(screen)
        self._draw_phase_overlays(screen)

    def _draw_top_hud(self, screen: pygame.Surface) -> None:
        # ヘッダー背景
        pygame.draw.rect(screen, (14, 18, 30), (0, 0, WINDOW_WIDTH, 102))
        pygame.draw.line(screen, COL_PANEL_BORDER, (0, 102), (WINDOW_WIDTH, 102), 2)

        # 中央タイマー＆大一番表示
        rem = self.remaining_sec
        timer_col = COL_ORANGE if self.is_climax else COL_GOLD
        timer_txt = f"{rem:04.1f}s"
        t_surf = get_font(34, bold=True).render(timer_txt, True, timer_col)
        screen.blit(t_surf, (WINDOW_WIDTH // 2 - t_surf.get_width() // 2, 6))

        sub_txt = "大一番!! 必殺ゲージ1.5倍!!" if self.is_climax else f"BPM {int(BPM)}  |  {'BLE実機' if self.use_ble else 'キーボード対戦'}"
        sub_col = COL_ORANGE if self.is_climax else COL_MUTED
        sub_surf = get_font(13, bold=self.is_climax).render(sub_txt, True, sub_col)
        screen.blit(sub_surf, (WINDOW_WIDTH // 2 - sub_surf.get_width() // 2, 44))

        # 土俵押し合いゲージ
        gr = pygame.Rect(330, 66, WINDOW_WIDTH - 660, 24)
        pygame.draw.rect(screen, (30, 36, 54), gr, border_radius=12)
        ratio = max(0.0, min(1.0, (self.display_position + DOHYO_LIMIT) / (2.0 * DOHYO_LIMIT)))
        mx = int(gr.left + ratio * gr.width)
        cx = gr.centerx
        if mx > cx:
            pygame.draw.rect(screen, TEAM_STYLE[1]["primary"], (cx, gr.top + 3, mx - cx, gr.height - 6), border_radius=6)
        elif mx < cx:
            pygame.draw.rect(screen, TEAM_STYLE[2]["primary"], (mx, gr.top + 3, cx - mx, gr.height - 6), border_radius=6)
        pygame.draw.rect(screen, COL_PANEL_BORDER, gr, 2, border_radius=12)
        pygame.draw.line(screen, COL_TEXT, (cx, gr.top - 3), (cx, gr.bottom + 3), 2)
        pygame.draw.circle(screen, COL_GOLD, (mx, gr.centery), 9)

        # 左右の接続ステータス＋シンクロ率バッジ
        for tid, rx in ((1, 22), (2, WINDOW_WIDTH - 302)):
            t = self.teams[tid]
            st = TEAM_STYLE[tid]
            rect = pygame.Rect(rx, 12, 280, 78)
            pygame.draw.rect(screen, COL_PANEL, rect, border_radius=12)
            pygame.draw.rect(screen, st["primary"], rect, 2, border_radius=12)
            n_surf = get_font(18, bold=True).render(st["name"], True, COL_TEXT)
            screen.blit(n_surf, (rect.left + 12, rect.top + 8))

            # シンクロ率を大きく表示
            sync_str = f"シンクロ率 {t.sync_rate_pct:3d}%"
            scol = COL_GOLD if t.sync_rate_pct >= 70 else (COL_GREEN if t.sync_rate_pct >= 40 else COL_MUTED)
            s_surf = get_font(16, bold=True).render(sync_str, True, scol)
            screen.blit(s_surf, (rect.right - s_surf.get_width() - 12, rect.top + 10))

            dot_col = COL_GREEN if t.ble_status == "connected" else (COL_GOLD if t.ble_status == "mock" else COL_ORANGE)
            pygame.draw.circle(screen, dot_col, (rect.left + 18, rect.top + 56), 5)
            d_surf = get_font(12).render(f"{t.ble_status.upper()}: {t.ble_detail}", True, COL_MUTED)
            screen.blit(d_surf, (rect.left + 30, rect.top + 48))

    def _draw_rhythm_bar(self, screen: pygame.Surface) -> None:
        """画面中央下のリズムタイムライン＆必殺技「ドン・ドン・休み・ドーン！」譜面"""
        bar = pygame.Rect(270, WINDOW_HEIGHT - 208, WINDOW_WIDTH - 540, 62)
        pygame.draw.rect(screen, (18, 22, 36), bar, border_radius=14)
        border_col = COL_GOLD if self.burst is not None else COL_PANEL_BORDER
        pygame.draw.rect(screen, border_col, bar, 2, border_radius=14)

        hit_x = bar.centerx
        # 判定ゾーン（PERFECT / GOOD）
        px_per_sec = 250.0
        good_w = int(GOOD_WINDOW_SEC * px_per_sec * 2)
        perf_w = int(PERFECT_WINDOW_SEC * px_per_sec * 2)
        pygame.draw.rect(screen, (38, 48, 72), (hit_x - good_w // 2, bar.top + 6, good_w, bar.height - 12), border_radius=8)
        pygame.draw.rect(screen, (72, 66, 34), (hit_x - perf_w // 2, bar.top + 6, perf_w, bar.height - 12), border_radius=6)
        pygame.draw.line(screen, COL_GOLD, (hit_x, bar.top + 2), (hit_x, bar.bottom - 2), 3)

        # 拍ノーツ（左右から中央へ、または右から左へ流れる見やすいタイムライン）
        # 右から左へ流れるスタンダード音ゲー方式
        base_t = self.song_time if self.phase in ("COUNTDOWN", "FIGHTING") else self.anim_time
        cur_b = int(math.floor(base_t / BEAT_SEC))
        for b_idx in range(cur_b - 2, cur_b + 6):
            dt_beat = (b_idx * BEAT_SEC) - base_t
            nx = int(hit_x + dt_beat * px_per_sec)
            if nx < bar.left + 16 or nx > bar.right - 16:
                continue

            # 必殺技中の専用ノーツラベル
            label = "ドン"
            ncol = COL_TEXT
            rad = 12
            if self.burst is not None and self.phase == "FIGHTING":
                step = b_idx - self.burst.start_beat
                if step in (0, 1):
                    label, ncol, rad = "ドン!", COL_GOLD, 16
                elif step == 2:
                    label, ncol, rad = "休み", COL_RED_WARN, 15
                elif step == 3:
                    label, ncol, rad = "ドーン!!", COL_ORANGE, 19
            elif b_idx % 4 == 0:
                ncol, rad = COL_GOLD, 14

            if rad >= 15:
                ls = get_font(12, bold=True).render(label, True, (18, 22, 32))
                pill_w = max(rad * 2 + 12, ls.get_width() + 14)
                pill_h = 30
                pr = pygame.Rect(nx - pill_w // 2, bar.centery - pill_h // 2, pill_w, pill_h)
                pygame.draw.rect(screen, ncol, pr, border_radius=12)
                pygame.draw.rect(screen, (20, 24, 38), pr, 2, border_radius=12)
                screen.blit(ls, (nx - ls.get_width() // 2, bar.centery - ls.get_height() // 2))
            else:
                pygame.draw.circle(screen, ncol, (nx, bar.centery), rad)
                pygame.draw.circle(screen, (20, 24, 38), (nx, bar.centery), rad, 2)

        # 必殺技中の攻守ガイドテキスト
        if self.burst is not None and self.phase == "FIGHTING":
            atk_name = TEAM_STYLE[self.burst.attacker_id]["short"]
            def_name = TEAM_STYLE[self.burst.defender_id]["short"]
            guide = f"【必殺】{atk_name}: ドン・ドン・休み・ドーン(+声)  |  【防御】{def_name}: 休み→弱ドン+短声で踏ん張り！"
            gs = get_font(15, bold=True).render(guide, True, COL_GOLD)
            screen.blit(gs, (WINDOW_WIDTH // 2 - gs.get_width() // 2, bar.top - 24))
        else:
            guide = "中央の金ラインに合わせて「ドン！」＋同時に「ヨイショ！」で息ぴったり！ (1拍休み＝ため攻撃)"
            gs = get_font(13).render(guide, True, COL_MUTED)
            screen.blit(gs, (WINDOW_WIDTH // 2 - gs.get_width() // 2, bar.top - 21))

    def _draw_bottom_panels(self, screen: pygame.Surface) -> None:
        """左右チームの必殺ゲージ・ため状態・掛け声メーター＆操作説明"""
        panel_y = WINDOW_HEIGHT - 134
        panel_h = 120
        for tid, px in ((1, 24), (2, WINDOW_WIDTH - 494)):
            t = self.teams[tid]
            st = TEAM_STYLE[tid]
            rect = pygame.Rect(px, panel_y, 470, panel_h)
            pygame.draw.rect(screen, COL_PANEL, rect, border_radius=14)
            pygame.draw.rect(screen, st["primary"], rect, 2, border_radius=14)

            # 必殺ゲージ (3段階)
            g_lbl = get_font(14, bold=True).render("必殺ゲージ (息ぴったり×3)", True, COL_TEXT)
            screen.blit(g_lbl, (rect.left + 14, rect.top + 10))

            # ため状態バッジ
            if t.charge_ready:
                ch_s = get_font(14, bold=True).render("★ ため完了 (x1.55)", True, COL_GOLD)
                screen.blit(ch_s, (rect.right - ch_s.get_width() - 14, rect.top + 10))
            elif t.voice_fatigued:
                fa_s = get_font(14, bold=True).render("⚠ 叫びっぱなし！息継ぎ！", True, COL_RED_WARN)
                screen.blit(fa_s, (rect.right - fa_s.get_width() - 14, rect.top + 10))

            seg_w = 138
            for i in range(3):
                sr = pygame.Rect(rect.left + 14 + i * (seg_w + 8), rect.top + 34, seg_w, 18)
                pygame.draw.rect(screen, (36, 42, 62), sr, border_radius=6)
                fill_frac = max(0.0, min(1.0, t.burst_gauge - i))
                if fill_frac > 0.0:
                    fc = COL_ORANGE if t.burst_gauge >= BURST_REQUIRED_GAUGE else COL_GOLD
                    pygame.draw.rect(screen, fc, (sr.left, sr.top, int(sr.width * fill_frac), sr.height), border_radius=6)
                pygame.draw.rect(screen, COL_PANEL_BORDER, sr, 1, border_radius=6)

            # マイク音量＆掛け声立ち上がりバー
            m_lbl = get_font(13).render("応援マイク（立ち上がり検知）", True, COL_MUTED)
            screen.blit(m_lbl, (rect.left + 14, rect.top + 60))
            if t.voice_flash_timer > 0.0:
                vs = get_font(14, bold=True).render("ヨイショ!! 検知!", True, COL_CYAN)
                screen.blit(vs, (rect.right - vs.get_width() - 14, rect.top + 58))

            mr = pygame.Rect(rect.left + 14, rect.top + 80, rect.width - 28, 16)
            pygame.draw.rect(screen, (20, 24, 38), mr, border_radius=8)
            mic_ratio = max(0.0, min(1.0, t.smooth_mic / MIC_LEVEL_MAX))
            mcol = COL_RED_WARN if t.voice_fatigued else (COL_CYAN if t.voice_flash_timer > 0 else COL_GREEN)
            pygame.draw.rect(screen, mcol, (mr.left, mr.top, int(mr.width * mic_ratio), mr.height), border_radius=8)
            # しきい値ライン
            th_x = mr.left + int(mr.width * (VOICE_ONSET_ABS / MIC_LEVEL_MAX))
            pygame.draw.line(screen, COL_GOLD, (th_x, mr.top - 2), (th_x, mr.bottom + 2), 2)

            # 操作ガイド
            if not self.use_ble:
                hint = "[S]弱 [A]中 [D]強  |  [W]掛け声" if tid == 1 else "[K]弱 [L]中 [J]強  |  [O]掛け声"
            else:
                hint = f"Arduino: {BLE_DEVICE_NAMES[tid]}  (基準 強:{int(t.tap_calib_peak)} 声:{int(t.mic_calib_peak)})"
            hs = get_font(12).render(hint, True, COL_MUTED)
            screen.blit(hs, (rect.left + 14, rect.top + 100))

        # 中央操作メモ
        mid_hint = "[SPACE]開始  [C]校正  [M]音  [R]リセット"
        ms = get_font(13).render(mid_hint, True, COL_MUTED)
        screen.blit(ms, (WINDOW_WIDTH // 2 - ms.get_width() // 2, WINDOW_HEIGHT - 26))

    def _draw_team_judge_popups(self, screen: pygame.Surface) -> None:
        for tid, bx in ((1, 240), (2, WINDOW_WIDTH - 240)):
            t = self.teams[tid]
            if t.last_judge_timer > 0.0 and t.last_judge_text:
                y_off = int((1.05 - t.last_judge_timer) * 28)
                surf = get_font(22, bold=True).render(t.last_judge_text, True, t.last_judge_color)
                screen.blit(surf, (bx - surf.get_width() // 2, 140 - y_off))

    def _draw_banners(self, screen: pygame.Surface) -> None:
        for bn in self.banners:
            s = get_font(bn.size, bold=True).render(bn.text, True, bn.color)
            sh = get_font(bn.size, bold=True).render(bn.text, True, (12, 14, 22))
            screen.blit(sh, (bn.x - s.get_width() // 2 + 2, bn.y + 2))
            screen.blit(s, (bn.x - s.get_width() // 2, bn.y))

    def _draw_phase_overlays(self, screen: pygame.Surface) -> None:
        if self.phase == "READY":
            card = pygame.Rect(WINDOW_WIDTH // 2 - 310, 128, 620, 130)
            pygame.draw.rect(screen, (18, 22, 36), card, border_radius=16)
            pygame.draw.rect(screen, COL_GOLD, card, 2, border_radius=16)
            t1 = get_font(28, bold=True).render("息ぴったり！応援トントン相撲 3D", True, COL_GOLD)
            t2 = get_font(18, bold=True).render("[SPACE] で取り組み開始！   [C] で5秒キャリブレーション", True, COL_TEXT)
            t3 = get_font(14).render("リズムに合わせて叩き、相方が同じ瞬間に「ヨイショ！」で強化！", True, COL_MUTED)
            screen.blit(t1, (card.centerx - t1.get_width() // 2, card.top + 16))
            screen.blit(t2, (card.centerx - t2.get_width() // 2, card.top + 60))
            screen.blit(t3, (card.centerx - t3.get_width() // 2, card.top + 96))

        elif self.phase == "CALIBRATING":
            rem = max(0.0, CALIBRATION_DURATION_SEC - self.calib_elapsed)
            card = pygame.Rect(WINDOW_WIDTH // 2 - 320, 128, 640, 140)
            pygame.draw.rect(screen, (18, 28, 42), card, border_radius=16)
            pygame.draw.rect(screen, COL_CYAN, card, 2, border_radius=16)
            t1 = get_font(26, bold=True).render(f"個人差キャリブレーション中... 残り {rem:.1f}秒", True, COL_CYAN)
            t2 = get_font(16).render("両チームとも普段の強さで叩いて、「ヨイショ！」と叫んでください", True, COL_TEXT)
            t3 = get_font(14).render("[SPACE] で今すぐ確定して完了", True, COL_MUTED)
            screen.blit(t1, (card.centerx - t1.get_width() // 2, card.top + 18))
            screen.blit(t2, (card.centerx - t2.get_width() // 2, card.top + 64))
            screen.blit(t3, (card.centerx - t3.get_width() // 2, card.top + 100))

        elif self.phase == "COUNTDOWN":
            rem_beats = int(math.ceil(-self.song_time / BEAT_SEC))
            txt = str(max(1, rem_beats)) if rem_beats >= 1 else "はっけよい!"
            s = get_font(78, bold=True).render(txt, True, COL_GOLD)
            sh = get_font(78, bold=True).render(txt, True, (10, 12, 20))
            screen.blit(sh, (WINDOW_WIDTH // 2 - s.get_width() // 2 + 4, 154))
            screen.blit(s, (WINDOW_WIDTH // 2 - s.get_width() // 2, 150))

        elif self.phase == "FINISHED":
            # 決着リザルト＆称号カード
            card = pygame.Rect(WINDOW_WIDTH // 2 - 410, 122, 820, 310)
            overlay = pygame.Surface((card.width, card.height), pygame.SRCALPHA)
            pygame.draw.rect(overlay, (16, 20, 34, 232), overlay.get_rect(), border_radius=18)
            screen.blit(overlay, card.topleft)
            wcol = TEAM_STYLE[self.winner]["primary"] if self.winner in (1, 2) else COL_GOLD
            pygame.draw.rect(screen, wcol, card, 3, border_radius=18)

            if self.winner in (1, 2):
                head = f"勝者：{TEAM_STYLE[self.winner]['name']}!!"
            else:
                head = "勝負あり：引き分け！"
            h_surf = get_font(34, bold=True).render(head, True, COL_GOLD)
            r_surf = get_font(16).render(self.win_reason, True, COL_TEXT)
            screen.blit(h_surf, (card.centerx - h_surf.get_width() // 2, card.top + 16))
            screen.blit(r_surf, (card.centerx - r_surf.get_width() // 2, card.top + 60))

            # 両チームの称号＆成績
            for idx, tid in enumerate((1, 2)):
                t = self.teams[tid]
                st = TEAM_STYLE[tid]
                title_name, title_desc = t.compute_title(is_winner=(self.winner == tid))
                sub = pygame.Rect(card.left + 22 + idx * 394, card.top + 96, 380, 158)
                pygame.draw.rect(screen, COL_PANEL, sub, border_radius=12)
                pygame.draw.rect(screen, st["primary"], sub, 2, border_radius=12)

                s1 = get_font(17, bold=True).render(st["name"], True, st["light"])
                s2 = get_font(24, bold=True).render(f"称号「{title_name}」", True, COL_GOLD)
                s3 = get_font(13).render(title_desc, True, COL_TEXT)
                stats = f"シンクロ率: {t.overall_sync_pct}%  |  最大連: {t.max_sync_streak}  |  ため: {t.charged_hits}  |  必殺: {t.burst_successes}"
                s4 = get_font(12).render(stats, True, COL_MUTED)
                screen.blit(s1, (sub.left + 14, sub.top + 12))
                screen.blit(s2, (sub.left + 14, sub.top + 42))
                screen.blit(s3, (sub.left + 14, sub.top + 82))
                screen.blit(s4, (sub.left + 14, sub.top + 118))

            foot = get_font(18, bold=True).render("[SPACE] でもう一番！   [R] で待機画面へ", True, COL_GREEN)
            screen.blit(foot, (card.centerx - foot.get_width() // 2, card.bottom - 38))


# =========================================================================
# 9. エントリーポイント
# =========================================================================
def main() -> None:
    parser = argparse.ArgumentParser(description="息ぴったり！応援トントン相撲 3D")
    parser.add_argument("--ble", action="store_true", help="2台のArduinoとBLE接続してプレイ")
    args = parser.parse_args()

    pygame.init()
    screen = pygame.display.set_mode((WINDOW_WIDTH, WINDOW_HEIGHT))
    pygame.display.set_caption(WINDOW_TITLE)
    clock = pygame.time.Clock()

    game = TontonSumo3DGame(use_ble=args.ble)
    game.start_ble()

    try:
        running = True
        while running:
            dt = clock.tick(FPS) / 1000.0
            for event in pygame.event.get():
                if not game.handle_event(event):
                    running = False
                    break
            game.update(dt)
            game.draw(screen)
            pygame.display.flip()
    finally:
        game.stop_ble()
        pygame.quit()


if __name__ == "__main__":
    main()
