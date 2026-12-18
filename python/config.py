"""トントン相撲 (tontonsumo) 設定ファイル

実機テスト時のバランス調整・BLE設定・3D画面設定・ランタイム保存設定をここに集約しています。
"""

from __future__ import annotations

import json
import os
from typing import Dict

# =========================================================
# 1. BLE 通信設定 (Arduino側と一致させる)
# =========================================================
SERVICE_UUID = "F000AC00-0451-4000-B000-000000000000"
NOTIFY_CHARACTERISTIC_UUID = "F000AC01-0451-4000-B000-000000000000"
COMMAND_CHARACTERISTIC_UUID = "F000AC02-0451-4000-B000-000000000000"

# Arduino側の LOCAL_NAME と合わせる
TEAM_DEVICE_NAMES = {
    1: "tontonsumo_1",  # 赤チーム (東)
    2: "tontonsumo_2",  # 青チーム (西)
}

# 名前での自動探索がうまくいかない場合のみアドレスを直接指定 (None なら名前で自動探索)
# macOS は UUID形式、Windows は MACアドレス形式
TEAM_DEVICE_ADDRESSES = {
    1: None,
    2: None,
}

BLE_SCAN_TIMEOUT_SEC = 4.0
BLE_RECONNECT_INTERVAL_SEC = 2.0

# =========================================================
# 2. リズム・試合時間・タイミング設定（息ぴったり！応援トントン相撲 3D）
# =========================================================
BPM = 100.0
BEAT_SEC = 60.0 / BPM                 # 0.600秒 / 拍
MATCH_DURATION_SEC = 45.0             # 1試合 45秒
CLIMAX_REMAINING_SEC = 10.0           # 残り10秒は「大一番」
COUNTDOWN_BEATS = 4                   # 開始前カウントダウン拍数 (3, 2, 1, はっけよい!)
COUNTDOWN_DURATION_SEC = COUNTDOWN_BEATS * BEAT_SEC
CALIBRATION_DURATION_SEC = 5.0        # 個人差キャリブレーション秒数

# タイミング判定ウィンドウ [秒]
PERFECT_WINDOW_SEC = 0.11             # ビタ押し (PERFECT)
GOOD_WINDOW_SEC = 0.21                # リズムOK (GOOD)
VOICE_SYNC_WINDOW_SEC = 0.22          # 叩きと掛け声の許容ズレ
VOICE_POST_GRACE_SEC = 0.16           # 叩き直後の「後追い掛け声」受付猶予

# =========================================================
# 3. センサ・ゲームバランス設定 (実機テスト中にここを調整)
# =========================================================
# 土俵の位置レンジ: -DOHYO_LIMIT (Team 1 側土俵際) ～ 0 (中央) ～ +DOHYO_LIMIT (Team 2 側土俵際)
DOHYO_LIMIT = 100.0

# 1回のトントンあたりの基本押し出し量
BASE_PUSH_POWER = 5.2

# リズム・シンクロ・ため倍率
RHYTHM_MULT_PERFECT = 1.30            # PERFECT倍率
RHYTHM_MULT_GOOD = 1.05               # GOOD倍率
RHYTHM_MULT_OFFBEAT = 0.45            # リズム外れ倍率
SYNC_BONUS_MULT = 1.55                # 「息ぴったり！」掛け声ボーナス倍率
SYNC_POST_BONUS_ADD = 0.55            # 後追い掛け声成立時の追加押し出し割合
CHARGE_BONUS_MULT = 1.55              # 「ため攻撃」倍率 (1拍休み・1段階)
CHARGE_BURST_GAUGE_MULT = 2.0         # 「ため攻撃」時の必殺ゲージ獲得倍率 (2倍)

# 叩きの強弱 (Arduinoから送られる tap_power: 0〜100)
TAP_POWER_CAP = 100
TAP_POWER_WEAK_MAX = 55               # 防御「踏ん張り」で許可される弱打の上限
TAP_POWER_MIN_MULT = 0.72
TAP_POWER_MAX_MULT = 1.35
TAP_POWER_MED_THRESHOLD = 45          # モニタ表示用: これ以上で「中」
TAP_POWER_STRONG_THRESHOLD = 75       # モニタ表示用: これ以上で「強」

# 応援マイク音量・掛け声（立ち上がり）検出・叫びっぱなし対策
MIC_LEVEL_MAX = 1000.0
MIC_THRESHOLD_X2 = 300.0              # モニタ/初期しきい値 (応援ライン)
MIC_THRESHOLD_X3 = 680.0              # モニタ/初期しきい値 (全力ライン)
CHEER_MULTIPLIERS = {1: 1, 2: 2, 3: 3}

VOICE_ONSET_ABS = 260.0               # 発声とみなす最小音量 (0〜1000)
VOICE_ONSET_DELTA = 120.0             # 直近平均からの急上昇しきい値
VOICE_RESET_LEVEL = 180.0             # 次の発声を受け付けるための静寂レベル
VOICE_HOLD_FATIGUE_SEC = 0.48         # これ以上大声継続で「叫びっぱなし」判定
VOICE_TAP_BLEED_GUARD_SEC = 0.025     # BLE実機時: 叩き直後の打撃音回り込みガード

# 必殺技「どすこいバースト」＆ 防御「踏ん張り」
BURST_REQUIRED_GAUGE = 3.0            # 満タン値 (通常: 息ぴったり3回 / 大一番: 2回)
BURST_GAUGE_GAIN_NORMAL = 1.0
BURST_GAUGE_GAIN_CLIMAX = 1.5
BURST_BASE_PUSH = 34.0                # 必殺技大成功時の押し出し力
BURST_NO_VOICE_PUSH = 14.0            # 最後の掛け声だけズレたときの強攻撃
GUARD_DAMAGE_REDUCTION = 0.65         # 踏ん張り成功時の威力カット率 (65%軽減)

# Arduino 初期しきい値 (settings.json のデフォルト値)
DEFAULT_VIB_THRESHOLD = 180.0
DEFAULT_VIB_MAX_DELTA = 900.0
DEFAULT_TAP_COOLDOWN_MS = 110.0
DEFAULT_MIC_NOISE_FLOOR_RAW = 60.0
DEFAULT_MIC_MAX_RAW_P2P = 1600.0

# 音量設定デフォルト (0〜100%)
DEFAULT_BEAT_VOLUME = 100.0           # リズム音（ピッピッピ・バースト合図）
DEFAULT_SE_VOLUME = 85.0              # 効果音（太鼓・掛け声・必殺・勝利など）

SETTINGS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings.json")


def default_team_settings() -> Dict[str, float]:
    return {
        "vib_threshold": DEFAULT_VIB_THRESHOLD,
        "vib_max_delta": DEFAULT_VIB_MAX_DELTA,
        "tap_cooldown_ms": DEFAULT_TAP_COOLDOWN_MS,
        "mic_threshold_x2": MIC_THRESHOLD_X2,
        "mic_threshold_x3": MIC_THRESHOLD_X3,
        "mic_noise_floor_raw": DEFAULT_MIC_NOISE_FLOOR_RAW,
        "mic_max_raw_p2p": DEFAULT_MIC_MAX_RAW_P2P,
    }


def default_audio_settings() -> Dict[str, float]:
    return {
        "beat_volume": DEFAULT_BEAT_VOLUME,
        "se_volume": DEFAULT_SE_VOLUME,
    }


def load_runtime_settings() -> Dict[int, Dict[str, float]]:
    result: Dict[int, Dict[str, float]] = {
        1: default_team_settings(),
        2: default_team_settings(),
    }
    if not os.path.exists(SETTINGS_PATH):
        return result
    try:
        with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
            raw = json.load(f)
        for tid in (1, 2):
            key = str(tid)
            if isinstance(raw, dict) and isinstance(raw.get(key), dict):
                defaults = default_team_settings()
                for k, dv in defaults.items():
                    val = raw[key].get(k, dv)
                    try:
                        defaults[k] = float(val)
                    except (TypeError, ValueError):
                        pass
                result[tid] = defaults
    except Exception:
        pass
    return result


def load_audio_settings() -> Dict[str, float]:
    result = default_audio_settings()
    if not os.path.exists(SETTINGS_PATH):
        return result
    try:
        with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict) and isinstance(raw.get("audio"), dict):
            for k, dv in result.items():
                val = raw["audio"].get(k, dv)
                try:
                    result[k] = max(0.0, min(100.0, float(val)))
                except (TypeError, ValueError):
                    pass
    except Exception:
        pass
    return result


def save_runtime_settings(
    team_settings: Dict[int, Dict[str, float]],
    audio_settings: Dict[str, float] | None = None,
) -> None:
    audio = load_audio_settings() if audio_settings is None else audio_settings
    payload: Dict[str, object] = {
        str(tid): {k: float(v) for k, v in team_settings[tid].items()}
        for tid in (1, 2)
        if tid in team_settings
    }
    payload["audio"] = {
        k: max(0.0, min(100.0, float(v)))
        for k, v in audio.items()
    }
    try:
        with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


# =========================================================
# 4. 画面・3Dデザイン設定
# =========================================================
WINDOW_WIDTH = 1280
WINDOW_HEIGHT = 780
FPS = 60
WINDOW_TITLE = "息ぴったり！応援トントン相撲 3D"

# カラーパレット
COLOR_BG = (20, 24, 38)
COLOR_BG_TOP = (16, 20, 34)
COLOR_BG_BOT = (30, 36, 56)
COLOR_PANEL = (26, 31, 48)
COLOR_PANEL_BORDER = (74, 86, 120)
COLOR_WOOD_DARK = (118, 76, 44)
COLOR_WOOD_LIGHT = (176, 126, 78)
COLOR_DOHYO_SAND = (227, 198, 146)
COLOR_DOHYO_RING = (188, 145, 76)
COLOR_TEXT_MAIN = (246, 244, 238)
COLOR_TEXT_MUTED = (162, 172, 198)
COLOR_GOLD = (248, 204, 72)
COLOR_GREEN = (74, 218, 140)
COLOR_YELLOW = (250, 204, 65)
COLOR_CYAN = (82, 214, 248)
COLOR_ORANGE = (255, 132, 62)
COLOR_RED_WARN = (246, 82, 82)

# チームカラー
TEAM_COLORS = {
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
