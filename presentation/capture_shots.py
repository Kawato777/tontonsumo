import math
import os
import sys

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_PY = os.path.join(BASE_DIR, "python")
sys.path.insert(0, PROJECT_PY)

import pygame
import config
import game

OUT_DIR = os.path.join(BASE_DIR, "presentation", "shots")
os.makedirs(OUT_DIR, exist_ok=True)


def make_app():
    pygame.init()
    screen = pygame.Surface((config.WINDOW_WIDTH, config.WINDOW_HEIGHT))
    app = game.TontonSumoApp(initial_screen="HOME")
    app.teams[1].ble_status = "connected"
    app.teams[1].ble_detail = "tontonsumo_1"
    app.teams[2].ble_status = "connected"
    app.teams[2].ble_detail = "tontonsumo_2"
    return app, screen


def capture_home():
    app, screen = make_app()
    app.anim_time = 1.2
    app.draw(screen)
    pygame.image.save(screen, os.path.join(OUT_DIR, "home.png"))
    print("Saved home.png")


def capture_battle_sync():
    app, screen = make_app()
    app.screen_mode = "BLE_GAME"
    app.phase = "FIGHTING"
    app.match_elapsed = 19.6
    app.song_time = 19.6
    app.anim_time = 19.6
    app.last_beat_index = int(app.song_time / config.BEAT_SEC)
    app.beat_pulse = 0.72
    app.position = 24.0
    app.display_position = 24.0
    app.dohyo_bounce = 0.22
    app.dohyo_tilt = 0.04

    t1 = app.teams[1]
    t2 = app.teams[2]

    cur_b = int(round(app.song_time / config.BEAT_SEC))
    t1.beat_results = {cur_b - 2: "PERFECT", cur_b - 1: "SYNC", cur_b: "SYNC"}
    t2.beat_results = {cur_b - 2: "GOOD", cur_b - 1: "MISS", cur_b: "GOOD"}

    t1.burst_gauge = 2.0
    t1.sync_streak = 3
    t1.recent_sync_window = [True, True, False, True, True, True]
    t1.smooth_mic = 640.0
    t1.mic_level = 680.0
    t1.voice_flash_timer = 0.22
    t1.hop_timer = 0.12
    t1.hop_power = 1.15
    t1.lunge = 0.75
    t1.arm_punch = 0.92
    app._set_team_judge(t1, "息ぴったり!! 3連 +13.6", config.COLOR_GOLD)
    app.set_rhythm_fx(
        t1, "SYNC", "良!! 息ぴったり!", "ビタ!!", config.COLOR_GOLD, offset=0.01, beat_idx=cur_b, duration=0.75
    )
    t1.rhythm_fx_timer = 0.56

    t2.burst_gauge = 1.0
    t2.charge_ready = True
    t2.recent_sync_window = [True, False, True, False, True]
    t2.smooth_mic = 220.0
    t2.mic_level = 220.0
    t2.hurt_recoil = 0.35
    app._set_team_judge(t2, "ため完了! 次の1撃1.55倍!", config.COLOR_GOLD)
    app.set_rhythm_fx(t2, "GOOD", "可!", "遅い", config.COLOR_CYAN, offset=0.12, beat_idx=cur_b, duration=0.68)
    t2.rhythm_fx_timer = 0.48

    cx = (app.display_position / config.DOHYO_LIMIT) * 3.1
    app._spawn_shockwave_3d(cx, 0.35, 0.0, 2.8, config.COLOR_GOLD)
    app.shockwaves[-1].radius = 1.65
    app._spawn_sparks_3d(cx, 1.35, 0.0, 22, config.COLOR_GOLD)

    app.draw(screen)
    pygame.image.save(screen, os.path.join(OUT_DIR, "battle_sync.png"))
    print("Saved battle_sync.png")


def capture_battle_burst():
    app, screen = make_app()
    app.screen_mode = "BLE_GAME"
    app.phase = "FIGHTING"
    app.match_elapsed = 37.2  # Climax! (remaining 7.8s)
    app.song_time = 37.2
    app.anim_time = 37.2
    app.beat_pulse = 0.65
    app.position = 42.0
    app.display_position = 42.0
    app.dohyo_bounce = 0.15
    app.cam_zoom = 0.5

    cur_b = int(math.floor(app.song_time / config.BEAT_SEC))
    app.burst = game.BurstSequence(
        attacker_id=1,
        defender_id=2,
        start_beat=cur_b - 1,
        step_status=["ok", "pending", "pending", "pending"],
        guard_rest_ok=True,
    )

    t1 = app.teams[1]
    t2 = app.teams[2]
    t1.burst_gauge = 3.0
    t1.smooth_mic = 780.0
    t1.mic_level = 800.0
    t1.voice_flash_timer = 0.2
    t1.lunge = 0.85
    t1.arm_punch = 0.9
    t1.recent_sync_window = [True, True, True, True, False, True]
    app._set_team_judge(t1, "ドン！ (1/2)", config.COLOR_GOLD)
    app.set_rhythm_fx(
        t1, "BURST_OK", "良!! ドン!", "1/2", config.COLOR_GOLD, offset=0.0, beat_idx=cur_b - 1, duration=0.7
    )
    t1.rhythm_fx_timer = 0.45

    t2.burst_gauge = 2.0
    t2.crouch_guard = 0.72
    t2.smooth_mic = 140.0
    t2.mic_level = 140.0
    t2.recent_sync_window = [True, True, False, True]
    app._set_team_judge(t2, "休み待機 → 弱ドン+短声!", config.COLOR_CYAN)

    cx = (app.display_position / config.DOHYO_LIMIT) * 3.1
    app._spawn_shockwave_3d(cx, 0.45, 0.0, 3.2, config.TEAM_COLORS[1]["light"])
    app.shockwaves[-1].radius = 1.9
    app._spawn_sparks_3d(cx, 1.3, 0.0, 20, config.COLOR_ORANGE)

    app.draw(screen)
    pygame.image.save(screen, os.path.join(OUT_DIR, "battle_burst.png"))
    print("Saved battle_burst.png")


def capture_monitor():
    app, screen = make_app()
    app.screen_mode = "MONITOR"
    app.tune_target = 1
    app.anim_time = 2.4

    t1 = app.teams[1]
    t2 = app.teams[2]

    t1.vib_history.clear()
    t2.vib_history.clear()
    n = 110
    for i in range(n):
        v1 = 45.0 + 18.0 * math.sin(i * 0.4)
        for center, amp in ((22, 840), (58, 760), (96, 890)):
            d = i - center
            if 0 <= d < 12:
                v1 = max(v1, amp * math.exp(-d * 0.34))
        t1.vib_history.append(v1)

        v2 = 28.0 + 12.0 * math.cos(i * 0.5)
        for center, amp in ((18, 460), (54, 380), (92, 530)):
            d = i - center
            if 0 <= d < 12:
                v2 = max(v2, amp * math.exp(-d * 0.36))
        t2.vib_history.append(v2)

    t1.vib_delta_peak = 890.0
    t1.recent_vib_max = 890.0
    t1.last_tap_power = 94
    t1.monitor_taps = 14
    t1.tap_flash_timer = 0.18
    t1.smooth_mic = 740.0
    t1.mic_level = 740.0
    t1.mic_raw_p2p = 1240

    t2.vib_delta_peak = 240.0
    t2.recent_vib_max = 530.0
    t2.last_tap_power = 79
    t2.monitor_taps = 12
    t2.tap_flash_timer = 0.0
    t2.smooth_mic = 420.0
    t2.mic_level = 420.0
    t2.mic_raw_p2p = 710

    app.draw(screen)
    pygame.image.save(screen, os.path.join(OUT_DIR, "monitor.png"))
    print("Saved monitor.png")


def capture_result():
    app, screen = make_app()
    app.screen_mode = "BLE_GAME"
    app.phase = "FINISHED"
    app.winner = 1
    app.win_reason = "土俵外へ押し出し勝利！"
    app.match_elapsed = 38.4
    app.finish_timer = 0.85
    app.position = 100.0
    app.display_position = 100.0

    t1 = app.teams[1]
    t2 = app.teams[2]
    t1.tap_attempts = 26
    t1.rhythm_hits = 23
    t1.sync_successes = 19
    t1.max_sync_streak = 6
    t1.charged_hits = 4
    t1.burst_successes = 2
    t1.recent_sync_window = [True, True, True, True, True, True]

    t2.tap_attempts = 24
    t2.rhythm_hits = 19
    t2.sync_successes = 11
    t2.max_sync_streak = 3
    t2.charged_hits = 2
    t2.burst_successes = 0
    t2.guard_successes = 1
    t2.recent_sync_window = [True, False, True, True, False]

    app.draw(screen)
    pygame.image.save(screen, os.path.join(OUT_DIR, "result.png"))
    print("Saved result.png")


if __name__ == "__main__":
    capture_home()
    capture_battle_sync()
    capture_battle_burst()
    capture_monitor()
    capture_result()
