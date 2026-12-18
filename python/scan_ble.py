"""周囲のBLEデバイスをスキャンしてアドレスとローカル名を表示する確認用スクリプト

macOS (CoreBluetooth) では dev.name に過去のデバイス名がキャッシュされることがあるため、
return_adv=True で最新の advertisement_data.local_name も合わせて確認します。
"""

import asyncio
import sys
from bleak import BleakScanner

import config


async def main() -> None:
    print(f"Scanning BLE devices for {config.BLE_SCAN_TIMEOUT_SEC:.1f}s...")
    discovered = await BleakScanner.discover(
        timeout=config.BLE_SCAN_TIMEOUT_SEC, return_adv=True
    )

    target_names = set(config.TEAM_DEVICE_NAMES.values())
    found_targets = []

    print("\n--- Discovered BLE Devices ---")
    for addr, (dev, adv) in discovered.items():
        live_name = adv.local_name or dev.name or "(no name)"
        cached_note = (
            f" (cached: {dev.name})"
            if adv.local_name and dev.name and adv.local_name != dev.name
            else ""
        )
        matched_name = None
        if adv.local_name in target_names:
            matched_name = adv.local_name
        elif dev.name in target_names:
            matched_name = dev.name

        mark = "  <-- TARGET" if matched_name else ""
        if matched_name:
            found_targets.append((matched_name, addr, adv.rssi))

        print(f"{addr}  {live_name}{cached_note}  [RSSI:{adv.rssi}]{mark}")

    print("\n--- Summary ---")
    if found_targets:
        for name, addr, rssi in found_targets:
            print(f"Found {name}: {addr} (RSSI: {rssi} dBm)")
    else:
        print(f"Target devices {sorted(target_names)} not found yet.")


if __name__ == "__main__":
    if sys.platform.startswith("win"):
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())
