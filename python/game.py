"""息ぴったり！応援トントン相撲 3D (tontonsumo) メインアプリケーション (Pygame)

起動するとホーム画面が開き、以下3つのモードをマウスまたは数字キーで選択できます：
  1. キーボード対戦モード（Arduino不要・3Dリズム対戦テスト用）
  2. Arduino 2台 対戦モード（BLE無線接続・3Dリズム本番対戦）
  3. Arduino 接続確認・センサ値確認＆しきい値調整モード（波形モニタ＆リアルタイム調整）

使い方:
  python game.py            # ホーム画面から開始
  python game.py --ble      # 直接 Arduino 2台 3D対戦モードで開始
  python game.py --monitor  # 直接 センサ確認＆しきい値調整モードで開始

キーボード操作（対戦モード）:
  赤チーム (東・左): [S]弱 / [A]中 / [D]強ドン  |  [W] 掛け声「ヨイショ！」
  青チーム (西・右): [K]弱 / [L]中 / [J]強ドン  |  [O] 掛け声「ヨイショ！」
  共通: [SPACE]開始・再戦  [C]センサゼロ点校正(BLE) / [V]個人差校正(5秒)
        [M]音ON/OFF  [R]待機画面  [ESC]ホームへ戻る
"""

from __future__ import annotations

import argparse
from array import array
from collections import deque
from dataclasses import dataclass, field
import math
import os
import random
from typing import Callable, Deque, Dict, List, Optional, Tuple

import pygame

import config
from ble_receiver import DualBLEReceiver


# =========================================================
# 1. フォントローダー & 和太鼓・拍子木シンセサイザー
# =========================================================
_FONT_CACHE: Dict[Tuple[int, bool], pygame.font.Font] = {}

_MAC_BOLD_FONTS = [
    "/System/Library/Fonts/ヒラギノ角ゴシック W8.ttc",
    "/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
]
_MAC_REGULAR_FONTS = [
    "/System/Library/Fonts/ヒラギノ丸ゴ ProN W4.ttc",
    "/System/Library/Fonts/ヒラギノ角ゴシック W4.ttc",
    "/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
]


def get_font(size: int, bold: bool = False) -> pygame.font.Font:
    key = (size, bold)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]

    candidates = _MAC_BOLD_FONTS if bold else _MAC_REGULAR_FONTS
    for path in candidates:
        if os.path.exists(path):
            font = pygame.font.Font(path, size)
            _FONT_CACHE[key] = font
            return font

    for name in ("meiryo", "yugothic", "msgothic", "notosanscjkjp", "hiraginosans"):
        matched = pygame.font.match_font(name, bold=bold)
        if matched:
            font = pygame.font.Font(matched, size)
            _FONT_CACHE[key] = font
            return font

    font = pygame.font.SysFont(None, size, bold=bold)
    _FONT_CACHE[key] = font
    return font


class SoundBank:
    """外部WAVファイル不要の和太鼓・拍子木・SEシンセサイザー"""

    BEAT_SOUND_KEYS = {"beat_strong", "beat_weak", "burst_cue"}

    def __init__(self) -> None:
        self.enabled = False
        self.muted = False
        self.beat_volume = config.DEFAULT_BEAT_VOLUME / 100.0
        self.se_volume = config.DEFAULT_SE_VOLUME / 100.0
        self.sounds: Dict[str, pygame.mixer.Sound] = {}
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=22050, size=-16, channels=1, buffer=512)
            self._build_sounds()
            self.set_volumes(config.DEFAULT_BEAT_VOLUME, config.DEFAULT_SE_VOLUME)
            self.enabled = True
        except Exception:
            self.enabled = False

    def set_volumes(self, beat_pct: float, se_pct: float) -> None:
        self.beat_volume = max(0.0, min(1.0, beat_pct / 100.0))
        self.se_volume = max(0.0, min(1.0, se_pct / 100.0))
        for key, snd in self.sounds.items():
            vol = self.beat_volume if key in self.BEAT_SOUND_KEYS else self.se_volume
            try:
                snd.set_volume(vol)
            except Exception:
                pass

    def _make_sound(self, samples: List[float]) -> pygame.mixer.Sound:
        buf = array("h", (max(-32767, min(32767, int(s * 32767))) for s in samples))
        return pygame.mixer.Sound(buffer=buf.tobytes())

    def _build_sounds(self) -> None:
        sr = 22050

        def woodblock(freq: float, dur: float, vol: float) -> pygame.mixer.Sound:
            n = int(sr * dur)
            out = []
            for i in range(n):
                t = i / sr
                env = math.exp(-t * 24.0)
                wave = (math.sin(math.tau * freq * t) + 0.45 * math.sin(math.tau * freq * 2.13 * t)) / 1.45
                out.append(max(-1.0, min(1.0, wave * env * vol)))
            return self._make_sound(out)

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

        self.sounds["beat_strong"] = woodblock(1040.0, 0.11, 0.92)
        self.sounds["beat_weak"] = woodblock(780.0, 0.09, 0.68)
        self.sounds["tap"] = taiko(160.0, 68.0, 0.16, 0.48)
        self.sounds["tap_strong"] = taiko(185.0, 58.0, 0.22, 0.62)
        self.sounds["sync"] = chime([587.3, 880.0, 1174.7], 0.28, 0.45)
        self.sounds["charge"] = chime([440.0, 659.3], 0.20, 0.28)
        self.sounds["burst_cue"] = woodblock(1320.0, 0.13, 0.96)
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


# =========================================================
# 2. モニタ表示用 ヘルパー
# =========================================================
def compute_cheer_tier(mic_level: float, x2_thr: float, x3_thr: float) -> int:
    if mic_level >= x3_thr:
        return 3
    if mic_level >= x2_thr:
        return 2
    return 1


def cheer_label(tier: int) -> str:
    if tier == 3:
        return "全力シャウト!!"
    if tier == 2:
        return "応援パワー!"
    return "通常"


def cheer_color(tier: int) -> Tuple[int, int, int]:
    if tier == 3:
        return config.COLOR_ORANGE
    if tier == 2:
        return config.COLOR_YELLOW
    return config.COLOR_GREEN


def tap_strength_label(tap_power: int) -> Tuple[str, Tuple[int, int, int]]:
    if tap_power >= config.TAP_POWER_STRONG_THRESHOLD:
        return "強", config.COLOR_ORANGE
    if tap_power >= config.TAP_POWER_MED_THRESHOLD:
        return "中", config.COLOR_YELLOW
    return "弱", config.COLOR_TEXT_MUTED


# =========================================================
# 3. 軽量 3D ソフトウェアレンダリングエンジン (Pure Python + Pygame)
# =========================================================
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

    def __init__(self, width: int, height: int, fov_deg: float = 44.0) -> None:
        self.width = width
        self.height = height
        self.cx = width * 0.5
        self.cy = height * 0.40
        self.focal = (height * 0.5) / math.tan(math.radians(fov_deg * 0.5))
        self.light_dir = v_norm((0.42, 0.84, 0.48))

        self.cam_pos: Vec3 = (0.0, 5.4, 11.8)
        self.cam_right: Vec3 = (1.0, 0.0, 0.0)
        self.cam_up: Vec3 = (0.0, 1.0, 0.0)
        self.cam_fwd: Vec3 = (0.0, 0.0, -1.0)
        self._draw_items: List[Tuple[float, str, tuple]] = []

    def set_viewport_center(self, cx: float, cy: float) -> None:
        self.cx = cx
        self.cy = cy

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
        # 上面 (+Y)
        self.add_face(
            list(reversed(top_ring)),
            top_color if top_color is not None else color,
            outline=outline,
            z_bias=z_bias,
        )
        # 底面 (-Y)
        self.add_face(bot_ring, color, outline=outline, z_bias=z_bias)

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


# =========================================================
# 4. UI・ゲーム状態データ構造
# =========================================================
@dataclass
class ClickableRegion:
    rect: pygame.Rect
    action: Callable[[], None]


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
    start_beat: int
    step_status: Dict[int, str] = field(default_factory=lambda: {0: "pending", 1: "pending", 2: "pending", 3: "pending"})
    step3_tap_ok: bool = False
    step3_voice_ok: bool = False
    step3_tap_power: int = 80
    guard_rest_ok: bool = True
    guard_tap_ok: bool = False
    guard_voice_ok: bool = False
    guard_succeeded: bool = False
    resolved: bool = False


@dataclass
class TeamState:
    team_id: int
    # BLE / センサモニタ状態
    ble_status: str = "disconnected"
    ble_detail: str = "未接続"
    last_ble_tap_count: Optional[int] = None
    arduino_clock_offset: Optional[float] = None
    mic_level: float = 40.0
    smooth_mic: float = 40.0
    mic_raw_p2p: int = 0
    vib_delta_peak: float = 0.0
    recent_vib_max: float = 0.0
    recent_vib_max_timer: float = 0.0
    vib_history: Deque[float] = field(default_factory=lambda: deque([0.0] * 110, maxlen=110))
    mic_history: Deque[float] = field(default_factory=lambda: deque([0.0] * 110, maxlen=110))
    monitor_taps: int = 0
    tap_flash_timer: float = 0.0
    last_tap_power: int = 50

    # 個人差キャリブレーション係数
    tap_calib_peak: float = 95.0
    mic_calib_peak: float = 820.0
    calib_samples_tap: List[float] = field(default_factory=list)
    calib_samples_mic: List[float] = field(default_factory=list)

    # マイク・掛け声立ち上がり検出（叫びっぱなし対策）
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
    last_judge_color: ColorRGB = config.COLOR_TEXT_MAIN
    last_judge_timer: float = 0.0

    # 太鼓の達人風 リズムバー判定エフェクト
    rhythm_fx_grade: str = ""
    rhythm_fx_label: str = ""
    rhythm_fx_sub: str = ""
    rhythm_fx_color: ColorRGB = config.COLOR_GOLD
    rhythm_fx_timer: float = 0.0
    rhythm_fx_max_time: float = 0.68
    rhythm_fx_offset: float = 0.0
    beat_results: Dict[int, str] = field(default_factory=dict)

    # 試合統計（シンクロ率＆称号用）
    match_taps: int = 0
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

    def tier_with(self, x2_thr: float, x3_thr: float) -> int:
        return compute_cheer_tier(self.mic_level, x2_thr, x3_thr)

    def multiplier_with(self, x2_thr: float, x3_thr: float) -> int:
        return config.CHEER_MULTIPLIERS[self.tier_with(x2_thr, x3_thr)]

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
        self.rhythm_fx_grade = ""
        self.rhythm_fx_label = ""
        self.rhythm_fx_sub = ""
        self.rhythm_fx_timer = 0.0
        self.rhythm_fx_offset = 0.0
        self.beat_results.clear()
        self.match_taps = 0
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


# =========================================================
# 5. メインアプリケーション (HOME / MONITOR / 3D GAME)
# =========================================================
class TontonSumoApp:
    def __init__(self, initial_screen: str = "HOME") -> None:
        self.screen_mode: str = initial_screen  # HOME | KEYBOARD_GAME | BLE_GAME | MONITOR
        self.team_settings: Dict[int, Dict[str, float]] = config.load_runtime_settings()
        self.audio_settings: Dict[str, float] = config.load_audio_settings()
        self.tune_target: int = 1  # 1 (赤) | 2 (青) | 0 (両チーム同時)

        self.receiver: Optional[DualBLEReceiver] = None
        self.ble_started: bool = False
        self.sound = SoundBank()
        self.sound.set_volumes(self.audio_settings["beat_volume"], self.audio_settings["se_volume"])
        self.renderer = Renderer3D(config.WINDOW_WIDTH, config.WINDOW_HEIGHT, fov_deg=44.0)

        # ゲームフェーズ: READY | CALIBRATING | COUNTDOWN | FIGHTING | FINISHED
        self.phase: str = "READY"
        self.song_time: float = 0.0
        self.countdown_elapsed: float = 0.0
        self.calib_elapsed: float = 0.0
        self.match_elapsed: float = 0.0
        self.finish_timer: float = 0.0
        self.winner: Optional[int] = None
        self.win_reason: str = ""

        # リズム管理
        self.last_beat_index: int = -1
        self.beat_pulse: float = 0.0

        # 土俵位置 (-100: 赤土俵際 ～ +100: 青土俵際)
        self.position: float = 0.0
        self.display_position: float = 0.0

        # 3D土俵台の物理バネ＆カメラ演出
        self.dohyo_bounce: float = 0.0
        self.dohyo_bounce_vel: float = 0.0
        self.dohyo_tilt: float = 0.0
        self.dohyo_tilt_vel: float = 0.0
        self.cam_shake: float = 0.0
        self.cam_zoom: float = 0.0
        self.anim_time: float = 0.0

        self.teams: Dict[int, TeamState] = {
            1: TeamState(team_id=1),
            2: TeamState(team_id=2),
        }
        self.burst: Optional[BurstSequence] = None
        self.burst_cooldown_until_beat: int = -1

        self.calibrating_banner_timer: float = 0.0
        self.toast_message: str = ""
        self.toast_timer: float = 0.0

        self.particles: List[Particle3D] = []
        self.shockwaves: List[Shockwave3D] = []
        self.banners: List[FloatingBanner] = []

        self._clickables: List[ClickableRegion] = []
        self._mouse_pos: Tuple[int, int] = (0, 0)

        if initial_screen in ("BLE_GAME", "MONITOR"):
            self.ensure_ble_started()
        elif initial_screen == "KEYBOARD_GAME":
            self._prepare_keyboard_mode()

    # ---------------------------------------------------------
    # モード切替 & BLE ライフサイクル
    # ---------------------------------------------------------
    @property
    def is_ble_game(self) -> bool:
        return self.screen_mode == "BLE_GAME"

    @property
    def remaining_sec(self) -> float:
        return max(0.0, config.MATCH_DURATION_SEC - self.match_elapsed)

    @property
    def is_climax(self) -> bool:
        return (
            self.screen_mode in ("KEYBOARD_GAME", "BLE_GAME")
            and self.phase == "FIGHTING"
            and self.remaining_sec <= config.CLIMAX_REMAINING_SEC
        )

    def ensure_ble_started(self) -> None:
        if not self.ble_started:
            self.receiver = DualBLEReceiver()
            self.receiver.start()
            self.ble_started = True
            for t in self.teams.values():
                t.ble_status = "scanning"
                t.ble_detail = "BLE探索中"
                t.mic_level = 0.0
                t.smooth_mic = 0.0

    def stop_ble(self) -> None:
        if self.receiver is not None:
            self.receiver.stop()
            self.receiver = None
        self.ble_started = False

    def _prepare_keyboard_mode(self) -> None:
        self.reset_to_ready()
        for t in self.teams.values():
            t.mic_level = 35.0
            t.smooth_mic = 35.0
            t.mic_baseline = 35.0

    def switch_screen(self, new_mode: str) -> None:
        self.screen_mode = new_mode
        self.particles.clear()
        self.shockwaves.clear()
        self.banners.clear()
        self.burst = None

        if new_mode == "KEYBOARD_GAME":
            self._prepare_keyboard_mode()
        elif new_mode == "BLE_GAME":
            self.ensure_ble_started()
            self.reset_to_ready()
            self.push_settings_to_arduino()
        elif new_mode == "MONITOR":
            self.ensure_ble_started()
            self.push_settings_to_arduino()

    def show_toast(self, message: str, duration: float = 2.0) -> None:
        self.toast_message = message
        self.toast_timer = duration

    # ---------------------------------------------------------
    # しきい値設定（チーム別） & Arduino への BLE 同期
    # ---------------------------------------------------------
    def _active_tune_team_ids(self) -> List[int]:
        return [1, 2] if self.tune_target == 0 else [self.tune_target]

    def set_tune_target(self, target: int) -> None:
        self.tune_target = target

    def adjust_setting(
        self, key: str, delta: float, min_val: float, max_val: float, sync_ble: bool = True
    ) -> None:
        target_ids = self._active_tune_team_ids()
        for tid in target_ids:
            s = self.team_settings[tid]
            s[key] = max(min_val, min(max_val, s[key] + delta))
            if s["vib_max_delta"] < s["vib_threshold"] + 60:
                s["vib_max_delta"] = min(4000.0, s["vib_threshold"] + 60)
            if s["mic_threshold_x3"] < s["mic_threshold_x2"] + 50:
                s["mic_threshold_x3"] = min(980.0, s["mic_threshold_x2"] + 50)

        config.save_runtime_settings(self.team_settings, self.audio_settings)
        if sync_ble:
            for tid in target_ids:
                self.push_settings_to_arduino(team_id=tid)

        who = "両チーム" if self.tune_target == 0 else config.TEAM_COLORS[self.tune_target]["name"]
        self.show_toast(f"{who} のしきい値を更新＆保存しました", 1.4)

    def adjust_audio_setting(self, key: str, delta: float, test_sound: Optional[str] = None) -> None:
        cur = self.audio_settings.get(key, 100.0)
        new_val = max(0.0, min(100.0, round((cur + delta) / 5.0) * 5.0))
        self.audio_settings[key] = new_val
        if new_val > 0 and self.sound.muted:
            self.sound.muted = False
        self.sound.set_volumes(self.audio_settings["beat_volume"], self.audio_settings["se_volume"])
        config.save_runtime_settings(self.team_settings, self.audio_settings)
        if test_sound:
            self.sound.play(test_sound)
        lbl = "リズム音(ピッ)" if key == "beat_volume" else "効果音(SE)"
        self.show_toast(f"{lbl} 音量: {int(new_val)}% を保存しました", 1.2)

    def toggle_mute(self) -> None:
        self.sound.muted = not self.sound.muted
        self.show_toast("音声をミュートしました" if self.sound.muted else "音声をONにしました", 1.2)

    def set_rhythm_fx(
        self,
        team: TeamState,
        grade: str,
        label: str,
        sub: str,
        color: ColorRGB,
        offset: float = 0.0,
        beat_idx: Optional[int] = None,
        duration: float = 0.68,
    ) -> None:
        team.rhythm_fx_grade = grade
        team.rhythm_fx_label = label
        team.rhythm_fx_sub = sub
        team.rhythm_fx_color = color
        team.rhythm_fx_timer = duration
        team.rhythm_fx_max_time = duration
        team.rhythm_fx_offset = offset
        if beat_idx is not None:
            team.beat_results[beat_idx] = grade

    def reset_settings_default(self) -> None:
        target_ids = self._active_tune_team_ids()
        for tid in target_ids:
            self.team_settings[tid] = config.default_team_settings()
        config.save_runtime_settings(self.team_settings, self.audio_settings)
        for tid in target_ids:
            self.push_settings_to_arduino(team_id=tid)
        who = "両チーム" if self.tune_target == 0 else config.TEAM_COLORS[self.tune_target]["name"]
        self.show_toast(f"{who} のしきい値を初期値に戻しました", 1.8)

    def copy_settings_to_other_team(self) -> None:
        if self.tune_target not in (1, 2):
            return
        src = self.tune_target
        dst = 2 if src == 1 else 1
        self.team_settings[dst] = dict(self.team_settings[src])
        config.save_runtime_settings(self.team_settings, self.audio_settings)
        self.push_settings_to_arduino(team_id=dst)
        self.show_toast(
            f"{config.TEAM_COLORS[src]['short']} の設定を {config.TEAM_COLORS[dst]['short']} へコピーしました",
            1.8,
        )

    def push_settings_to_arduino(self, team_id: Optional[int] = None) -> None:
        if self.receiver is None:
            return
        targets = [team_id] if team_id is not None else [1, 2]
        for tid in targets:
            s = self.team_settings[tid]
            self.receiver.send_vib_config(
                s["vib_threshold"],
                s["vib_max_delta"],
                s["tap_cooldown_ms"],
                team_id=tid,
            )
            self.receiver.send_mic_config(
                s["mic_noise_floor_raw"],
                s["mic_max_raw_p2p"],
                team_id=tid,
            )

    def calibrate_sensors(self, team_id: Optional[int] = None) -> None:
        """Arduino側の振動センサゼロ点再校正 (CAL)"""
        self.calibrating_banner_timer = 0.9
        if self.receiver is not None:
            self.receiver.send_calibrate(team_id=team_id)
        if team_id is None:
            self.show_toast("両チームの振動センサへゼロ点校正 (CAL) を送信しました！", 1.8)
        else:
            self.show_toast(f"{config.TEAM_COLORS[team_id]['name']} へゼロ点校正 (CAL) を送信しました！", 1.6)

    def start_personal_calibration(self) -> None:
        """試合前の5秒間 個人差キャリブレーション（強打＆掛け声基準化）"""
        self.phase = "CALIBRATING"
        self.calib_elapsed = 0.0
        for t in self.teams.values():
            t.calib_samples_tap.clear()
            t.calib_samples_mic.clear()

    def finish_personal_calibration(self) -> None:
        for t in self.teams.values():
            if t.calib_samples_tap:
                t.tap_calib_peak = max(40.0, min(100.0, max(t.calib_samples_tap)))
            if t.calib_samples_mic:
                t.mic_calib_peak = max(350.0, min(1000.0, max(t.calib_samples_mic)))
        self.phase = "READY"
        self._add_banner(config.WINDOW_WIDTH * 0.5, 220, "個人差キャリブレーション完了！", config.COLOR_GREEN, 30)

    # ---------------------------------------------------------
    # 試合フロー
    # ---------------------------------------------------------
    def start_match(self) -> None:
        self.phase = "COUNTDOWN"
        self.countdown_elapsed = 0.0
        self.song_time = -config.COUNTDOWN_BEATS * config.BEAT_SEC
        self.last_beat_index = -config.COUNTDOWN_BEATS - 1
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

        if self.is_ble_game:
            # 試合直前の自動ゼロ点校正は行わず、設定画面(settings.json)の値をそのまま適用
            self.push_settings_to_arduino()

    def reset_to_ready(self) -> None:
        self.phase = "READY"
        self.countdown_elapsed = 0.0
        self.match_elapsed = 0.0
        self.winner = None
        self.win_reason = ""
        self.finish_timer = 0.0
        self.position = 0.0
        self.display_position = 0.0
        self.burst = None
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
        cx = (self.display_position / config.DOHYO_LIMIT) * 3.1
        win_col = config.TEAM_COLORS[winner]["primary"] if winner in (1, 2) else config.COLOR_GOLD
        self._spawn_sparks_3d(cx, 1.4, 0.0, 48, win_col)

    # ---------------------------------------------------------
    # 入力正規化・掛け声立ち上がり検出（叫びっぱなし対策）
    # ---------------------------------------------------------
    def _voice_onset_threshold(self, team_id: int) -> float:
        # MONITOR画面で調整した応援(x2)しきい値と連動させる
        ts_x2 = self.team_settings[team_id]["mic_threshold_x2"]
        return max(140.0, min(650.0, ts_x2 * 0.88))

    def _normalize_tap_power(self, team: TeamState, raw_power: int) -> int:
        scaled = (raw_power / max(40.0, team.tap_calib_peak)) * 100.0
        return max(10, min(config.TAP_POWER_CAP, int(round(scaled))))

    def _normalize_mic(self, team: TeamState, raw_mic: float) -> float:
        scaled = (raw_mic / max(350.0, team.mic_calib_peak)) * 850.0
        return max(0.0, min(config.MIC_LEVEL_MAX, scaled))

    def _update_voice_detector(self, team: TeamState, dt: float) -> None:
        now = self.song_time
        mic = self._normalize_mic(team, team.mic_level)
        onset_abs = self._voice_onset_threshold(team.team_id)
        reset_lvl = min(config.VOICE_RESET_LEVEL, onset_abs * 0.68)

        if self.phase == "CALIBRATING" and team.mic_level > 120.0:
            team.calib_samples_mic.append(team.mic_level)

        if team.voice_flash_timer > 0.0:
            team.voice_flash_timer = max(0.0, team.voice_flash_timer - dt)

        if mic <= reset_lvl:
            if team.voice_active and not team.last_voice_onset_used and self.phase == "FIGHTING":
                team.voice_missed_or_fatigued += 1
            team.voice_active = False
            team.voice_fatigued = False
            team.voice_hold_time = 0.0
            team.mic_baseline += (mic - team.mic_baseline) * min(1.0, dt * 6.0)
            return

        if not team.voice_active:
            is_spike = (mic >= onset_abs) and (
                (mic - team.mic_baseline) >= config.VOICE_ONSET_DELTA or mic >= onset_abs * 1.15
            )
            bleed_guard = (
                self.is_ble_game
                and (0.0 <= (now - team.last_tap_time) < config.VOICE_TAP_BLEED_GUARD_SEC)
                and (mic < onset_abs * 1.6)
            )
            if is_spike and not bleed_guard:
                team.voice_active = True
                team.voice_hold_time = 0.0
                team.voice_fatigued = False
                self._on_voice_onset(team, now)
        else:
            team.voice_hold_time += dt
            if team.voice_hold_time >= config.VOICE_HOLD_FATIGUE_SEC and not team.voice_fatigued:
                team.voice_fatigued = True
                if self.phase == "FIGHTING":
                    team.voice_missed_or_fatigued += 1
                    self._set_team_judge(team, "叫びっぱなし！息継ぎ！", config.COLOR_RED_WARN)

    def _on_voice_onset(self, team: TeamState, now: float) -> None:
        team.last_voice_onset_time = now
        team.last_voice_onset_used = False
        team.voice_flash_timer = 0.28
        if self.phase == "FIGHTING":
            team.voice_onsets_total += 1

        # 必殺技 Step 3 (ドーン！) での掛け声判定
        if self.phase == "FIGHTING" and self.burst is not None and not self.burst.resolved:
            step3_time = (self.burst.start_beat + 3) * config.BEAT_SEC
            if abs(now - step3_time) <= config.GOOD_WINDOW_SEC + 0.06:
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

        # 直前の叩きに対する「後追い掛け声」判定
        if self.phase == "FIGHTING" and team.pending_sync is not None:
            pend = team.pending_sync
            if now <= pend.expire_time:
                team.pending_sync = None
                team.last_voice_onset_used = True
                self._apply_post_sync_bonus(team, pend)

    # ---------------------------------------------------------
    # 叩きイベント処理（リズム・連打対策・ため・必殺・踏ん張り）
    # ---------------------------------------------------------
    def trigger_tap(
        self,
        team_id: int,
        count: int = 1,
        tap_power: int = 55,
        event_song_time: Optional[float] = None,
    ) -> None:
        if count <= 0:
            return
        team = self.teams[team_id]
        now = self.song_time if event_song_time is None else event_song_time
        clamped_raw = max(0, min(100, int(tap_power)))
        power = self._normalize_tap_power(team, clamped_raw)

        team.last_tap_power = clamped_raw
        team.last_tap_time = now
        team.tap_flash_timer = 0.25
        team.monitor_taps += count

        if self.screen_mode == "MONITOR":
            return

        if self.phase == "CALIBRATING":
            team.calib_samples_tap.append(float(clamped_raw))
            self._animate_tap(team, power, is_sync=False)
            self.sound.play("tap")
            return

        if self.screen_mode not in ("KEYBOARD_GAME", "BLE_GAME") or self.phase != "FIGHTING":
            self._animate_tap(team, power, is_sync=False)
            self.sound.play("tap")
            return

        nearest_beat = int(round(now / config.BEAT_SEC))
        offset = now - nearest_beat * config.BEAT_SEC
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
            self._set_team_judge(team, "連打無効！(1拍1回)", config.COLOR_TEXT_MUTED)
            self.set_rhythm_fx(team, "SPAM", "不可", "連打!", config.COLOR_RED_WARN, offset=offset, duration=0.52)
            self._animate_tap(team, 20, is_sync=False)
            return

        team.match_taps += 1
        team.tap_attempts += 1

        # リズム判定
        if abs_offset <= config.PERFECT_WINDOW_SEC:
            grade = "PERFECT"
            rhythm_mult = config.RHYTHM_MULT_PERFECT
        elif abs_offset <= config.GOOD_WINDOW_SEC:
            grade = "GOOD"
            rhythm_mult = config.RHYTHM_MULT_GOOD
        else:
            grade = "OFF"
            rhythm_mult = config.RHYTHM_MULT_OFFBEAT

        team.last_consumed_beat = nearest_beat
        strength_mult = config.TAP_POWER_MIN_MULT + (power / 100.0) * (
            config.TAP_POWER_MAX_MULT - config.TAP_POWER_MIN_MULT
        )

        if grade == "OFF":
            team.charge_ready = False
            team.sync_streak = 0
            team.record_sync_result(False)
            push = config.BASE_PUSH_POWER * rhythm_mult * strength_mult
            self._apply_push(team_id, push)
            self._animate_tap(team, power, is_sync=False)
            self.sound.play("tap")
            self._set_team_judge(team, f"リズム外れ +{push:.1f}", config.COLOR_TEXT_MUTED)
            sub_dir = "早い←" if offset < 0 else "→遅い"
            self.set_rhythm_fx(team, "MISS", "不可", sub_dir, config.COLOR_RED_WARN, offset=offset, beat_idx=nearest_beat)
            return

        team.rhythm_hits += 1

        # ため攻撃チェック（早叩きでも直前拍を休んでいれば確実に発動）
        was_charged = team.charge_ready or (
            nearest_beat >= 1 and prev_any_tap_beat < nearest_beat - 1 and self.burst is None
        )
        team.charge_ready = False
        charge_mult = config.CHARGE_BONUS_MULT if was_charged else 1.0
        if was_charged:
            team.charged_hits += 1

        base_push = config.BASE_PUSH_POWER * rhythm_mult * strength_mult * charge_mult

        # 掛け声シンクロチェック（先出し or 同時）
        voice_dt = abs(now - team.last_voice_onset_time)
        has_fresh_voice = (
            (not team.last_voice_onset_used)
            and (not team.voice_fatigued)
            and (voice_dt <= config.VOICE_SYNC_WINDOW_SEC)
        )

        timing_sub = "ビタ!!" if abs_offset <= 0.045 else ("早い" if offset < 0 else "遅い")
        if has_fresh_voice:
            team.last_voice_onset_used = True
            team.pending_sync = None
            total_push = base_push * config.SYNC_BONUS_MULT
            self._apply_push(team_id, total_push)
            self._reward_sync_success(team, total_push, was_charged, grade)
            self._animate_tap(team, power, is_sync=True)
            self.sound.play("sync")
            lbl = "良!! 息ぴったり!" if grade == "PERFECT" else "可! 息ぴったり!"
            self.set_rhythm_fx(team, "SYNC", lbl, timing_sub, config.COLOR_GOLD, offset=offset, beat_idx=nearest_beat, duration=0.75)
        else:
            self._apply_push(team_id, base_push)
            self._animate_tap(team, power, is_sync=False)
            self.sound.play("tap_strong" if was_charged or power >= 75 else "tap")
            team.pending_sync = PendingSyncTap(
                tap_time=now,
                expire_time=now + config.VOICE_POST_GRACE_SEC,
                base_push=base_push,
                was_charged=was_charged,
                rhythm_grade=grade,
            )
            tag = "ため強打!" if was_charged else ("ビタ押し!" if grade == "PERFECT" else "ドン!")
            col = config.COLOR_GOLD if was_charged else config.TEAM_COLORS[team_id]["light"]
            self._set_team_judge(team, f"{tag} +{base_push:.1f}", col)
            if grade == "PERFECT":
                self.set_rhythm_fx(team, "PERFECT", "良!!", "ため!" if was_charged else timing_sub, config.COLOR_GOLD, offset=offset, beat_idx=nearest_beat)
            else:
                self.set_rhythm_fx(team, "GOOD", "可!", timing_sub, config.COLOR_CYAN, offset=offset, beat_idx=nearest_beat)

    def _apply_post_sync_bonus(self, team: TeamState, pend: PendingSyncTap) -> None:
        bonus_push = pend.base_push * config.SYNC_POST_BONUS_ADD
        total_push = pend.base_push + bonus_push
        self._apply_push(team.team_id, bonus_push)
        self._reward_sync_success(team, total_push, pend.was_charged, pend.rhythm_grade)
        lbl = "良!! 息ぴったり!" if pend.rhythm_grade == "PERFECT" else "可! 息ぴったり!"
        self.set_rhythm_fx(
            team,
            "SYNC",
            lbl,
            "声シンクロ!",
            config.COLOR_GOLD,
            offset=team.rhythm_fx_offset,
            beat_idx=team.last_consumed_beat,
            duration=0.75,
        )
        self.sound.play("sync")

    def _reward_sync_success(self, team: TeamState, total_push: float, was_charged: bool, grade: str) -> None:
        team.sync_successes += 1
        team.sync_streak += 1
        team.max_sync_streak = max(team.max_sync_streak, team.sync_streak)
        team.record_sync_result(True)

        gain = config.BURST_GAUGE_GAIN_CLIMAX if self.is_climax else config.BURST_GAUGE_GAIN_NORMAL
        if was_charged:
            gain *= config.CHARGE_BURST_GAUGE_MULT
        team.burst_gauge = min(config.BURST_REQUIRED_GAUGE, team.burst_gauge + gain)

        cx = (self.display_position / config.DOHYO_LIMIT) * 3.1
        self._spawn_shockwave_3d(cx, 0.35, 0.0, 2.8, config.COLOR_GOLD)
        self._spawn_sparks_3d(cx, 1.3, 0.0, 18, config.COLOR_GOLD)
        self.cam_shake = max(self.cam_shake, 0.24 if was_charged else 0.16)

        prefix = "ため息ぴったり(2倍)!!" if was_charged else "息ぴったり!!"
        self._set_team_judge(team, f"{prefix} {team.sync_streak}連 +{total_push:.1f}", config.COLOR_GOLD)
        self._try_start_burst_for(team.team_id)

    def _try_start_burst_for(self, team_id: int) -> None:
        if self.phase != "FIGHTING" or self.burst is not None:
            return
        team = self.teams[team_id]
        if team.burst_gauge < config.BURST_REQUIRED_GAUGE - 1e-6:
            return
        current_beat = max(0, int(math.floor(self.song_time / config.BEAT_SEC)))
        if current_beat < self.burst_cooldown_until_beat:
            return

        start_beat = current_beat + 2
        defender_id = 2 if team_id == 1 else 1
        self.burst = BurstSequence(attacker_id=team_id, defender_id=defender_id, start_beat=start_beat)
        self.teams[1].pending_sync = None
        self.teams[2].pending_sync = None
        self.teams[1].charge_ready = False
        self.teams[2].charge_ready = False
        self.sound.play("burst_cue")
        self._add_banner(
            config.WINDOW_WIDTH * 0.5,
            195,
            f"{config.TEAM_COLORS[team_id]['name']} どすこいバースト予告!!",
            config.TEAM_COLORS[team_id]["light"],
            34,
        )

    def _handle_tap_during_burst(
        self, team: TeamState, power: int, nearest_beat: int, abs_offset: float, now: float
    ) -> bool:
        assert self.burst is not None
        b = self.burst
        step = nearest_beat - b.start_beat

        if step < 0:
            if team.team_id == b.attacker_id:
                self._set_team_judge(team, "待って！合図から！", config.COLOR_ORANGE)
                return True
            return False

        if team.team_id == b.attacker_id:
            offset_b = now - nearest_beat * config.BEAT_SEC
            if step in (0, 1):
                if b.step_status[step] == "pending":
                    if abs_offset <= config.GOOD_WINDOW_SEC:
                        b.step_status[step] = "ok"
                        self._animate_tap(team, 85, is_sync=True)
                        self.sound.play("tap_strong")
                        self._set_team_judge(team, f"ドン！ ({step + 1}/2)", config.COLOR_GOLD)
                        self.set_rhythm_fx(team, "BURST_OK", "良!! ドン!", f"{step + 1}/2", config.COLOR_GOLD, offset=offset_b, beat_idx=nearest_beat)
                    else:
                        self._fail_burst("リズムズレ！バースト不発！")
                else:
                    self._fail_burst("余計に叩いた！バースト不発！")
                return True
            if step == 2:
                self._fail_burst("休みで叩いた！バースト不発！")
                return True
            if step == 3:
                if b.step_status[3] == "pending":
                    if abs_offset <= config.GOOD_WINDOW_SEC + 0.04:
                        b.step3_tap_ok = True
                        b.step3_tap_power = power
                        b.step_status[3] = "ok"
                        if (
                            (not team.last_voice_onset_used)
                            and (not team.voice_fatigued)
                            and abs(now - team.last_voice_onset_time) <= config.VOICE_SYNC_WINDOW_SEC + 0.05
                        ):
                            team.last_voice_onset_used = True
                            b.step3_voice_ok = True
                        self._animate_tap(team, 100, is_sync=True)
                        self.sound.play("tap_strong")
                        self.set_rhythm_fx(team, "BURST_OK", "良!! ドーン!!", "フィニッシュ!", config.COLOR_ORANGE, offset=offset_b, beat_idx=nearest_beat, duration=0.8)
                        self._check_burst_step3_immediate()
                    else:
                        self._fail_burst("フィニッシュズレ！不発！")
                return True
            return True

        if team.team_id == b.defender_id:
            offset_b = now - nearest_beat * config.BEAT_SEC
            if step in (0, 1):
                return False
            if step == 2:
                b.guard_rest_ok = False
                self._set_team_judge(team, "休めず！踏ん張り失敗！", config.COLOR_RED_WARN)
                self.set_rhythm_fx(team, "BURST_NG", "不可!", "休みで叩いた", config.COLOR_RED_WARN, offset=offset_b, beat_idx=nearest_beat)
                self._animate_tap(team, power, is_sync=False)
                return True
            if step == 3:
                if not b.guard_rest_ok:
                    self._set_team_judge(team, "構え未完了！", config.COLOR_RED_WARN)
                    self.set_rhythm_fx(team, "BURST_NG", "不可!", "構え失敗", config.COLOR_RED_WARN, offset=offset_b)
                    return True
                if power > config.TAP_POWER_WEAK_MAX:
                    b.guard_rest_ok = False
                    self._set_team_judge(team, "強すぎ！弱く叩いて！", config.COLOR_RED_WARN)
                    self.set_rhythm_fx(team, "BURST_NG", "不可!", "強すぎ!", config.COLOR_RED_WARN, offset=offset_b)
                    return True
                if abs_offset <= config.GOOD_WINDOW_SEC + 0.05:
                    b.guard_tap_ok = True
                    team.crouch_guard = 0.65
                    if (
                        (not team.last_voice_onset_used)
                        and (not team.voice_fatigued)
                        and abs(now - team.last_voice_onset_time) <= config.VOICE_SYNC_WINDOW_SEC + 0.05
                    ):
                        team.last_voice_onset_used = True
                        b.guard_voice_ok = True
                    self.set_rhythm_fx(team, "GOOD", "可! 弱ドン!", "声合わせ!", config.COLOR_CYAN, offset=offset_b, beat_idx=nearest_beat)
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
            self._set_team_judge(defender, "踏ん張り成功!! 65%軽減!", config.COLOR_CYAN)
            self.set_rhythm_fx(defender, "GUARD_OK", "良!! 踏ん張り!", "65%軽減!", config.COLOR_CYAN, duration=0.85)
            cx = (self.display_position / config.DOHYO_LIMIT) * 3.1
            self._spawn_shockwave_3d(cx, 0.9, 0.0, 2.4, config.COLOR_CYAN)
            self._check_burst_step3_immediate()

    def _check_burst_step3_immediate(self) -> None:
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
        atk_short = config.TEAM_COLORS[b.attacker_id]["short"]
        self._set_team_judge(attacker, reason, config.COLOR_RED_WARN)
        self.set_rhythm_fx(attacker, "BURST_NG", "不可!!", "バースト不発", config.COLOR_RED_WARN, duration=0.8)
        self._add_banner(config.WINDOW_WIDTH * 0.5, 200, f"{atk_short} {reason}", config.COLOR_RED_WARN, 30)
        current_beat = max(0, int(math.floor(self.song_time / config.BEAT_SEC)))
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

        cx = (self.display_position / config.DOHYO_LIMIT) * 3.1
        atk_short = config.TEAM_COLORS[b.attacker_id]["short"]
        atk_light = config.TEAM_COLORS[b.attacker_id]["light"]
        if b.step3_tap_ok and b.step3_voice_ok:
            attacker.burst_successes += 1
            push = config.BURST_BASE_PUSH
            if b.guard_succeeded:
                push *= (1.0 - config.GUARD_DAMAGE_REDUCTION)
                msg = f"{atk_short} バースト！(踏ん張り軽減 +{push:.1f})"
                banner_col = config.COLOR_CYAN
            else:
                msg = f"{atk_short} どすこいバースト炸裂!! +{push:.1f}"
                banner_col = atk_light
            self._apply_push(b.attacker_id, push)
            defender.hurt_recoil = 1.0 if not b.guard_succeeded else 0.35
            self.cam_shake = 0.52 if not b.guard_succeeded else 0.25
            self.dohyo_bounce_vel += 9.5
            self.sound.play("burst_hit")
            self._spawn_shockwave_3d(cx, 0.6, 0.0, 4.6, banner_col)
            self._spawn_sparks_3d(cx, 1.5, 0.0, 38, banner_col)
            self._add_banner(config.WINDOW_WIDTH * 0.5, 190, msg, banner_col, 34)
        elif b.step3_tap_ok:
            push = config.BURST_NO_VOICE_PUSH * (0.5 if b.guard_succeeded else 1.0)
            self._apply_push(b.attacker_id, push)
            self.cam_shake = 0.22
            self.sound.play("tap_strong")
            self._add_banner(config.WINDOW_WIDTH * 0.5, 195, f"{atk_short} 掛け声ズレ！強攻撃どまり +{push:.1f}", config.COLOR_ORANGE, 28)
        else:
            self.sound.play("burst_fail")
            self._add_banner(config.WINDOW_WIDTH * 0.5, 195, f"{atk_short} フィニッシュ失敗！不発！", config.COLOR_RED_WARN, 28)

        current_beat = max(0, int(math.floor(self.song_time / config.BEAT_SEC)))
        self.burst_cooldown_until_beat = current_beat + 2
        self.burst = None

        if self.phase == "FIGHTING":
            self._try_start_burst_for(b.defender_id)

    def _update_burst_sequence(self) -> None:
        if self.burst is None or self.burst.resolved:
            return
        b = self.burst
        t = self.song_time

        for s in (0, 1):
            deadline = (b.start_beat + s) * config.BEAT_SEC + config.GOOD_WINDOW_SEC
            if t > deadline and b.step_status[s] == "pending":
                self._fail_burst(f"Step{s + 1} 空振り！バースト不発！")
                return

        step2_deadline = (b.start_beat + 2) * config.BEAT_SEC + config.GOOD_WINDOW_SEC
        if t > step2_deadline and b.step_status[2] == "pending":
            b.step_status[2] = "ok"
            if b.guard_rest_ok:
                self._set_team_judge(self.teams[b.defender_id], "今！弱ドン＋短声！", config.COLOR_CYAN)

        step3_deadline = (b.start_beat + 3) * config.BEAT_SEC + config.GOOD_WINDOW_SEC + 0.05
        if t > step3_deadline:
            self._resolve_burst_step3()

    # ---------------------------------------------------------
    # 押し出し・アニメーション・3Dエフェクト
    # ---------------------------------------------------------
    def _apply_push(self, team_id: int, amount: float) -> None:
        direction = 1.0 if team_id == 1 else -1.0
        self.position = max(-config.DOHYO_LIMIT, min(config.DOHYO_LIMIT, self.position + direction * amount))
        self.dohyo_tilt_vel += direction * min(4.5, amount * 0.16)

        if self.position >= config.DOHYO_LIMIT:
            self._finish_match(1, "土俵外へ押し出し勝利！")
        elif self.position <= -config.DOHYO_LIMIT:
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
                    x=x, y=y, z=z,
                    vx=math.cos(ang) * spd,
                    vy=random.uniform(2.0, 6.2),
                    vz=math.sin(ang) * spd,
                    color=color if random.random() < 0.7 else config.COLOR_GOLD,
                    radius=random.uniform(0.06, 0.15),
                    life=random.uniform(0.30, 0.65),
                    max_life=0.65,
                )
            )

    def _spawn_shockwave_3d(self, x: float, y: float, z: float, max_r: float, color: ColorRGB) -> None:
        self.shockwaves.append(Shockwave3D(x, y, z, 0.3, max_r, color, 0.34, 0.34))

    # ---------------------------------------------------------
    # BLE ポーリング & キーボードモック更新
    # ---------------------------------------------------------
    def _poll_ble(self) -> None:
        if self.receiver is None:
            return

        while not self.receiver.status_queue.empty():
            ev = self.receiver.status_queue.get_nowait()
            team = self.teams[ev.team_id]
            prev_status = team.ble_status
            team.ble_status = ev.status
            team.ble_detail = ev.detail
            if ev.status in ("disconnected", "error"):
                team.last_ble_tap_count = None
                team.arduino_clock_offset = None
            elif ev.status == "connected" and prev_status != "connected":
                self.push_settings_to_arduino(team_id=ev.team_id)

        while not self.receiver.packet_queue.empty():
            pkt = self.receiver.packet_queue.get_nowait()
            team = self.teams[pkt.team_id]
            if self.screen_mode != "KEYBOARD_GAME":
                team.mic_level = max(0.0, min(config.MIC_LEVEL_MAX, pkt.mic_level))
            team.mic_raw_p2p = pkt.mic_raw_p2p
            team.vib_delta_peak = pkt.vib_delta_peak
            team.vib_history.append(pkt.vib_delta_peak)
            team.mic_history.append(pkt.mic_level)

            if pkt.vib_delta_peak >= team.recent_vib_max:
                team.recent_vib_max = pkt.vib_delta_peak
                team.recent_vib_max_timer = 2.0

            event_time = self.song_time
            if pkt.arduino_ms is not None and pkt.received_at > 0.0:
                ard_sec = pkt.arduino_ms / 1000.0
                est_offset = pkt.received_at - ard_sec
                if team.arduino_clock_offset is None:
                    team.arduino_clock_offset = est_offset
                else:
                    team.arduino_clock_offset = min(team.arduino_clock_offset + 0.002, est_offset)
                latency = max(0.0, min(0.12, pkt.received_at - (ard_sec + team.arduino_clock_offset)))
                event_time = self.song_time - latency

            if team.last_ble_tap_count is None or pkt.tap_count < team.last_ble_tap_count:
                team.last_ble_tap_count = pkt.tap_count
            else:
                delta = pkt.tap_count - team.last_ble_tap_count
                team.last_ble_tap_count = pkt.tap_count
                if delta > 0 and self.screen_mode != "KEYBOARD_GAME":
                    self.trigger_tap(
                        pkt.team_id,
                        count=min(delta, 5),
                        tap_power=pkt.tap_power,
                        event_song_time=event_time,
                    )

    def _update_mock_mic(self, dt: float, keys: pygame.key.ScancodeWrapper) -> None:
        if self.screen_mode != "KEYBOARD_GAME":
            return
        for tid, kcode in ((1, pygame.K_w), (2, pygame.K_o)):
            t = self.teams[tid]
            if keys[kcode]:
                t.mic_level = min(config.MIC_LEVEL_MAX, max(760.0, t.mic_level + 1600.0 * dt))
            else:
                t.mic_level = max(35.0, t.mic_level - 5500.0 * dt)

    # ---------------------------------------------------------
    # イベント処理 & メイン更新
    # ---------------------------------------------------------
    def handle_event(self, event: pygame.event.Event) -> bool:
        if event.type == pygame.QUIT:
            return False

        if event.type == pygame.MOUSEMOTION:
            self._mouse_pos = event.pos

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            pos = event.pos
            for region in self._clickables:
                if region.rect.collidepoint(pos):
                    region.action()
                    return True

        if event.type == pygame.KEYDOWN:
            if self.screen_mode == "HOME":
                if event.key == pygame.K_ESCAPE:
                    return False
                elif event.key == pygame.K_1:
                    self.switch_screen("KEYBOARD_GAME")
                elif event.key == pygame.K_2:
                    self.switch_screen("BLE_GAME")
                elif event.key == pygame.K_3:
                    self.switch_screen("MONITOR")
                return True

            if self.screen_mode == "MONITOR":
                if event.key == pygame.K_ESCAPE:
                    self.switch_screen("HOME")
                elif event.key == pygame.K_c:
                    self.calibrate_sensors()
                elif event.key == pygame.K_1:
                    self.set_tune_target(1)
                elif event.key == pygame.K_2:
                    self.set_tune_target(2)
                elif event.key == pygame.K_0:
                    self.set_tune_target(0)
                elif event.key == pygame.K_SPACE:
                    self.switch_screen("BLE_GAME")
                return True

            # KEYBOARD_GAME / BLE_GAME 共通
            if event.key == pygame.K_ESCAPE:
                self.switch_screen("HOME")
                return True

            if event.key == pygame.K_m:
                self.sound.muted = not self.sound.muted
            elif event.key == pygame.K_SPACE:
                if self.phase in ("READY", "FINISHED"):
                    self.start_match()
                elif self.phase == "CALIBRATING":
                    self.finish_personal_calibration()
            elif event.key == pygame.K_c:
                if self.is_ble_game:
                    self.calibrate_sensors()
                elif self.phase in ("READY", "FINISHED"):
                    self.start_personal_calibration()
            elif event.key == pygame.K_v and self.phase in ("READY", "FINISHED"):
                self.start_personal_calibration()
            elif event.key == pygame.K_r:
                self.reset_to_ready()
            # Team 1 (赤) 弱/中/強
            elif event.key == pygame.K_s:
                self.trigger_tap(1, tap_power=32)
            elif event.key in (pygame.K_a, pygame.K_f):
                self.trigger_tap(1, tap_power=62)
            elif event.key == pygame.K_d:
                self.trigger_tap(1, tap_power=95)
            # Team 2 (青) 弱/中/強
            elif event.key == pygame.K_k:
                self.trigger_tap(2, tap_power=32)
            elif event.key == pygame.K_l:
                self.trigger_tap(2, tap_power=62)
            elif event.key == pygame.K_j:
                self.trigger_tap(2, tap_power=95)

        return True

    def _on_new_beat(self, beat_idx: int) -> None:
        self.beat_pulse = 1.0
        if self.phase == "COUNTDOWN":
            self.sound.play("beat_strong" if beat_idx == 0 else "beat_weak")
            return
        if self.phase != "FIGHTING":
            return

        if self.burst is not None and beat_idx >= self.burst.start_beat:
            step = beat_idx - self.burst.start_beat
            if step in (0, 1, 3):
                self.sound.play("burst_cue")
            else:
                self.sound.play("beat_weak")
        else:
            self.sound.play("beat_strong" if (beat_idx % 4 == 0) else "beat_weak")

        if self.burst is None:
            for tid in (1, 2):
                self._try_start_burst_for(tid)

    def update(self, dt: float) -> None:
        dt = min(0.05, max(0.001, dt))
        self.anim_time += dt
        self._poll_ble()
        keys = pygame.key.get_pressed()
        self._update_mock_mic(dt, keys)

        self.toast_timer = max(0.0, self.toast_timer - dt)
        self.calibrating_banner_timer = max(0.0, self.calibrating_banner_timer - dt)

        for t in self.teams.values():
            t.smooth_mic += (t.mic_level - t.smooth_mic) * min(1.0, dt * 15.0)
            t.tap_flash_timer = max(0.0, t.tap_flash_timer - dt)
            if t.recent_vib_max_timer > 0:
                t.recent_vib_max_timer -= dt
                if t.recent_vib_max_timer <= 0:
                    t.recent_vib_max = t.vib_delta_peak

        if self.screen_mode not in ("KEYBOARD_GAME", "BLE_GAME"):
            return

        if self.phase == "CALIBRATING":
            self.calib_elapsed += dt
            for t in self.teams.values():
                self._update_voice_detector(t, dt)
            if self.calib_elapsed >= config.CALIBRATION_DURATION_SEC:
                self.finish_personal_calibration()

        elif self.phase == "COUNTDOWN":
            self.countdown_elapsed += dt
            self.song_time += dt
            beat_idx = int(math.floor(self.song_time / config.BEAT_SEC))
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
                self._add_banner(config.WINDOW_WIDTH * 0.5, 210, "はっけよい、のこった!!", config.COLOR_GOLD, 42)

        elif self.phase == "FIGHTING":
            self.song_time += dt
            self.match_elapsed += dt

            beat_idx = int(math.floor(self.song_time / config.BEAT_SEC))
            if beat_idx > self.last_beat_index:
                self.last_beat_index = beat_idx
                self._on_new_beat(beat_idx)

            # 「1拍休み」の受付窓が閉じた瞬間に金色オーラ点灯
            if self.burst is None and beat_idx >= 0:
                if self.song_time > beat_idx * config.BEAT_SEC + config.GOOD_WINDOW_SEC:
                    for t in self.teams.values():
                        if t.last_any_tap_beat < beat_idx and not t.charge_ready:
                            t.charge_ready = True
                            self.sound.play("charge")

            for t in self.teams.values():
                self._update_voice_detector(t, dt)
                if t.pending_sync is not None and self.song_time > t.pending_sync.expire_time:
                    t.pending_sync = None
                    t.sync_streak = 0
                    t.record_sync_result(False)

            self._update_burst_sequence()

            # 45秒タイムアップ判定（必殺シーケンス中は決着まで延長）
            if self.match_elapsed >= config.MATCH_DURATION_SEC and self.burst is None:
                if self.position > 0.5:
                    self._finish_match(1, "時間切れ判定！赤チーム優勢勝ち！")
                elif self.position < -0.5:
                    self._finish_match(2, "時間切れ判定！青チーム優勢勝ち！")
                else:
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

        # 3D物理・アニメーション更新
        self.beat_pulse = max(0.0, self.beat_pulse - dt * 4.5)
        self.display_position += (self.position - self.display_position) * min(1.0, dt * 11.0)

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
            t.rhythm_fx_timer = max(0.0, t.rhythm_fx_timer - dt)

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

    # =========================================================
    # 6. 共通 UI ヘルパー & 描画ディスパッチャ
    # =========================================================
    def _draw_button(
        self,
        screen: pygame.Surface,
        rect: pygame.Rect,
        label: str,
        action: Callable[[], None],
        bg: Tuple[int, int, int] = (44, 52, 76),
        border: Tuple[int, int, int] = config.COLOR_PANEL_BORDER,
        text_color: Tuple[int, int, int] = config.COLOR_TEXT_MAIN,
        font_size: int = 16,
        bold: bool = True,
    ) -> None:
        hovered = rect.collidepoint(self._mouse_pos)
        draw_bg = tuple(min(255, c + 18) for c in bg) if hovered else bg
        pygame.draw.rect(screen, draw_bg, rect, border_radius=10)
        pygame.draw.rect(screen, config.COLOR_GOLD if hovered else border, rect, width=2, border_radius=10)
        txt = get_font(font_size, bold=bold).render(label, True, text_color)
        screen.blit(txt, (rect.centerx - txt.get_width() // 2, rect.centery - txt.get_height() // 2))
        self._clickables.append(ClickableRegion(rect=rect, action=action))

    def _draw_toast(self, screen: pygame.Surface) -> None:
        if self.toast_timer <= 0 or not self.toast_message:
            return
        surf = get_font(15, bold=True).render(self.toast_message, True, config.COLOR_BG)
        pad_x, pad_y = 22, 10
        w = surf.get_width() + pad_x * 2
        h = surf.get_height() + pad_y * 2
        rect = pygame.Rect(config.WINDOW_WIDTH // 2 - w // 2, config.WINDOW_HEIGHT - 84, w, h)
        pygame.draw.rect(screen, config.COLOR_GOLD, rect, border_radius=12)
        screen.blit(surf, (rect.left + pad_x, rect.top + pad_y))

    def _draw_gradient_bg(self, screen: pygame.Surface, climax: bool = False) -> None:
        top_c = (44, 18, 28) if climax else config.COLOR_BG_TOP
        bot_c = (68, 28, 38) if climax else config.COLOR_BG_BOT
        for y in range(0, config.WINDOW_HEIGHT, 8):
            frac = y / config.WINDOW_HEIGHT
            c = (
                int(top_c[0] + (bot_c[0] - top_c[0]) * frac),
                int(top_c[1] + (bot_c[1] - top_c[1]) * frac),
                int(top_c[2] + (bot_c[2] - top_c[2]) * frac),
            )
            pygame.draw.rect(screen, c, (0, y, config.WINDOW_WIDTH, 8))

    def draw(self, screen: pygame.Surface) -> None:
        self._clickables.clear()
        if self.screen_mode == "HOME":
            self._draw_home_screen(screen)
        elif self.screen_mode == "MONITOR":
            self._draw_monitor_screen(screen)
        else:
            self._draw_game_screen(screen)
        self._draw_toast(screen)

    # =========================================================
    # 7. 画面 1: ホーム画面 (3D背景デモ付き)
    # =========================================================
    def _draw_home_screen(self, screen: pygame.Surface) -> None:
        cx = config.WINDOW_WIDTH // 2
        self._draw_gradient_bg(screen, climax=False)

        # 上部背景に3Dミニ土俵＆力士2体を回転表示
        self.renderer.set_viewport_center(cx, 150)
        self.renderer.begin_frame()
        ang = math.sin(self.anim_time * 0.7) * 0.45
        self.renderer.set_camera((math.sin(ang) * 14.0, 5.2, math.cos(ang) * 14.0), (0.0, 1.0, 0.0))
        self._add_dohyo_stage_3d(by=-0.2, tilt=(0.0, 0.0, 0.0), with_pillars=False)
        self._add_rikishi_3d(1, -1.65, 0.04, 0.0, facing=1, fall=0.0, demo=True)
        self._add_rikishi_3d(2, 1.65, 0.04, 0.0, facing=-1, fall=0.0, demo=True)
        self.renderer.flush(screen)

        # 半透明オーバーレイで文字を見やすく
        dim = pygame.Surface((config.WINDOW_WIDTH, 225), pygame.SRCALPHA)
        dim.fill((14, 18, 30, 130))
        screen.blit(dim, (0, 0))

        title = get_font(48, bold=True).render("息ぴったり！応援トントン相撲 3D", True, config.COLOR_GOLD)
        shadow = get_font(48, bold=True).render("息ぴったり！応援トントン相撲 3D", True, (10, 12, 22))
        screen.blit(shadow, (cx - title.get_width() // 2 + 3, 38))
        screen.blit(title, (cx - title.get_width() // 2, 34))

        sub = get_font(18, bold=False).render(
            "2対2 リズム協力 IoT 対戦ゲーム  ―  100 BPM 叩き × 掛け声シンクロ × どすこいバースト",
            True,
            config.COLOR_TEXT_MAIN,
        )
        screen.blit(sub, (cx - sub.get_width() // 2, 102))

        cards = [
            (
                "1",
                "キーボード 3D対戦",
                "Arduino不要ですぐ遊べるテストモード",
                [
                    "・100 BPMリズム＋掛け声シンクロを再現",
                    "・1拍休み「ため攻撃」＆必殺「バースト」",
                    "・防御「踏ん張り」・大一番・称号も完全動作",
                ],
                config.COLOR_GOLD,
                (52, 46, 30),
                lambda: self.switch_screen("KEYBOARD_GAME"),
            ),
            (
                "2",
                "Arduino 2台 3D対戦",
                "BLE無線で2台を繋ぐ本番対戦モード",
                [
                    "・tontonsumo_1 / tontonsumo_2 を自動接続",
                    "・設定画面で調整・保存した値をそのまま使用",
                    "・[V]個人差校正＆叫びっぱなし対策搭載",
                ],
                config.TEAM_COLORS[1]["primary"],
                (54, 34, 42),
                lambda: self.switch_screen("BLE_GAME"),
            ),
            (
                "3",
                "設定（センサ・音量・しきい値）",
                "接続確認・生波形・音量・しきい値調整",
                [
                    "・2台のBLE接続状態＆リアルタイム波形表示",
                    "・振動・マイクのしきい値＆クールダウン調整",
                    "・リズム音(ピッ)＆効果音の音量調整・試聴",
                ],
                config.COLOR_GREEN,
                (28, 52, 44),
                lambda: self.switch_screen("MONITOR"),
            ),
        ]

        card_w = 376
        card_h = 336
        gap = 28
        start_x = cx - (card_w * 3 + gap * 2) // 2
        card_y = 248

        for idx, (num, title_txt, desc, bullets, accent, tint, action) in enumerate(cards):
            rect = pygame.Rect(start_x + idx * (card_w + gap), card_y, card_w, card_h)
            hovered = rect.collidepoint(self._mouse_pos)
            bg = tuple(min(255, c + 14) for c in tint) if hovered else config.COLOR_PANEL
            pygame.draw.rect(screen, bg, rect, border_radius=20)
            pygame.draw.rect(
                screen,
                config.COLOR_GOLD if hovered else accent,
                rect,
                width=4 if hovered else 2,
                border_radius=20,
            )

            num_badge = pygame.Rect(rect.left + 20, rect.top + 20, 44, 44)
            pygame.draw.rect(screen, accent, num_badge, border_radius=12)
            ns = get_font(24, bold=True).render(num, True, config.COLOR_BG)
            screen.blit(ns, (num_badge.centerx - ns.get_width() // 2, num_badge.centery - ns.get_height() // 2))

            t_surf = get_font(22, bold=True).render(title_txt, True, config.COLOR_TEXT_MAIN)
            screen.blit(t_surf, (rect.left + 20, rect.top + 80))

            d_surf = get_font(14, bold=False).render(desc, True, accent)
            screen.blit(d_surf, (rect.left + 20, rect.top + 114))

            pygame.draw.line(
                screen,
                config.COLOR_PANEL_BORDER,
                (rect.left + 20, rect.top + 146),
                (rect.right - 20, rect.top + 146),
                1,
            )

            for bi, btxt in enumerate(bullets):
                bs = get_font(14, bold=False).render(btxt, True, config.COLOR_TEXT_MUTED)
                screen.blit(bs, (rect.left + 20, rect.top + 164 + bi * 30))

            cta = pygame.Rect(rect.left + 20, rect.bottom - 56, rect.width - 40, 38)
            pygame.draw.rect(screen, accent if hovered else (26, 30, 46), cta, border_radius=10)
            pygame.draw.rect(screen, accent, cta, width=2, border_radius=10)
            cta_lbl = get_font(15, bold=True).render(
                f"クリック または [{num}] キーで開く",
                True,
                config.COLOR_BG if hovered else config.COLOR_TEXT_MAIN,
            )
            screen.blit(cta_lbl, (cta.centerx - cta_lbl.get_width() // 2, cta.centery - cta_lbl.get_height() // 2))
            self._clickables.append(ClickableRegion(rect=rect, action=action))

        summary = pygame.Rect(64, 616, config.WINDOW_WIDTH - 128, 92)
        pygame.draw.rect(screen, (18, 22, 34), summary, border_radius=14)
        pygame.draw.rect(screen, config.COLOR_PANEL_BORDER, summary, width=1, border_radius=14)

        s1 = self.team_settings[1]
        s2 = self.team_settings[2]
        line1 = (
            f"赤({config.TEAM_DEVICE_NAMES[1]}): 振動 {int(s1['vib_threshold'])}〜{int(s1['vib_max_delta'])} "
            f"(CD {int(s1['tap_cooldown_ms'])}ms) / マイク x2:{int(s1['mic_threshold_x2'])} x3:{int(s1['mic_threshold_x3'])}"
        )
        line2 = (
            f"青({config.TEAM_DEVICE_NAMES[2]}): 振動 {int(s2['vib_threshold'])}〜{int(s2['vib_max_delta'])} "
            f"(CD {int(s2['tap_cooldown_ms'])}ms) / マイク x2:{int(s2['mic_threshold_x2'])} x3:{int(s2['mic_threshold_x3'])}"
        )
        l1_surf = get_font(13).render(line1, True, config.TEAM_COLORS[1]["light"])
        l2_surf = get_font(13).render(line2, True, config.TEAM_COLORS[2]["light"])
        screen.blit(l1_surf, (summary.centerx - l1_surf.get_width() // 2, summary.top + 12))
        screen.blit(l2_surf, (summary.centerx - l2_surf.get_width() // 2, summary.top + 38))

        ble_note = (
            f"BLE状態:  東={self.teams[1].ble_status.upper()}   |   "
            f"西={self.teams[2].ble_status.upper()}   |   "
            f"音量: ピッ音 {int(self.audio_settings['beat_volume'])}% / 効果音 {int(self.audio_settings['se_volume'])}%   |   [ESC] で終了"
        )
        ble_surf = get_font(12).render(ble_note, True, config.COLOR_TEXT_MUTED)
        screen.blit(ble_surf, (summary.centerx - ble_surf.get_width() // 2, summary.top + 64))

    # =========================================================
    # 8. 画面 2: Arduino 接続確認・センサ値＆しきい値調整画面
    # =========================================================
    def _draw_monitor_screen(self, screen: pygame.Surface) -> None:
        screen.fill(config.COLOR_BG)
        header = pygame.Rect(0, 0, config.WINDOW_WIDTH, 72)
        pygame.draw.rect(screen, (18, 22, 34), header)
        pygame.draw.line(screen, config.COLOR_PANEL_BORDER, (0, 72), (config.WINDOW_WIDTH, 72), 2)

        self._draw_button(
            screen, pygame.Rect(20, 16, 130, 40), "← ホーム", lambda: self.switch_screen("HOME"), font_size=15
        )
        title = get_font(22, bold=True).render("Arduino 接続確認・センサ値＆音量・しきい値設定", True, config.COLOR_GOLD)
        title_center_x = (160 + (config.WINDOW_WIDTH - 360)) // 2
        screen.blit(title, (title_center_x - title.get_width() // 2, 22))

        self._draw_button(
            screen,
            pygame.Rect(config.WINDOW_WIDTH - 348, 16, 152, 40),
            "両台 ゼロ点校正",
            lambda: self.calibrate_sensors(),
            bg=(32, 74, 58),
            border=config.COLOR_GREEN,
            font_size=14,
        )
        self._draw_button(
            screen,
            pygame.Rect(config.WINDOW_WIDTH - 184, 16, 164, 40),
            "3D対戦へ進む →",
            lambda: self.switch_screen("BLE_GAME"),
            bg=(110, 42, 48),
            border=config.TEAM_COLORS[1]["primary"],
            font_size=14,
        )

        card_w = (config.WINDOW_WIDTH - 72) // 2
        card_h = 342
        self._draw_monitor_team_card(screen, 1, pygame.Rect(24, 84, card_w, card_h))
        self._draw_monitor_team_card(screen, 2, pygame.Rect(config.WINDOW_WIDTH - 24 - card_w, 84, card_w, card_h))

        tune_rect = pygame.Rect(24, 438, config.WINDOW_WIDTH - 48, 326)
        self._draw_threshold_tuning_panel(screen, tune_rect)

    def _draw_monitor_team_card(self, screen: pygame.Surface, team_id: int, rect: pygame.Rect) -> None:
        team = self.teams[team_id]
        tcol = config.TEAM_COLORS[team_id]
        ts = self.team_settings[team_id]
        x2_thr = ts["mic_threshold_x2"]
        x3_thr = ts["mic_threshold_x3"]
        is_selected = self.tune_target in (0, team_id)

        pygame.draw.rect(screen, config.COLOR_PANEL, rect, border_radius=16)
        border_col = (
            config.COLOR_GOLD
            if team.tap_flash_timer > 0
            else (tcol["primary"] if is_selected else config.COLOR_PANEL_BORDER)
        )
        pygame.draw.rect(screen, border_col, rect, width=3 if (team.tap_flash_timer > 0 or is_selected) else 1, border_radius=16)

        title_hit = pygame.Rect(rect.left + 8, rect.top + 8, rect.width - 224, 52)
        self._clickables.append(ClickableRegion(rect=title_hit, action=lambda tid=team_id: self.set_tune_target(tid)))

        title = get_font(20, bold=True).render(f"{tcol['name']}  ({config.TEAM_DEVICE_NAMES[team_id]})", True, config.COLOR_TEXT_MAIN)
        screen.blit(title, (rect.left + 16, rect.top + 12))

        status_colors = {
            "connected": config.COLOR_GREEN,
            "scanning": config.COLOR_YELLOW,
            "connecting": config.COLOR_YELLOW,
            "disconnected": (220, 90, 90),
            "error": (240, 70, 70),
        }
        dot_col = status_colors.get(team.ble_status, config.COLOR_TEXT_MUTED)
        pygame.draw.circle(screen, dot_col, (rect.left + 22, rect.top + 50), 6)
        st = get_font(13).render(f"{team.ble_status.upper()} : {team.ble_detail}", True, config.COLOR_TEXT_MUTED)
        screen.blit(st, (rect.left + 35, rect.top + 41))

        lamp_rect = pygame.Rect(rect.right - 208, rect.top + 12, 102, 34)
        lamp_on = team.tap_flash_timer > 0
        pygame.draw.rect(screen, config.COLOR_GOLD if lamp_on else (24, 28, 42), lamp_rect, border_radius=8)
        pygame.draw.rect(screen, config.COLOR_GOLD, lamp_rect, width=1, border_radius=8)
        lamp_txt = get_font(13, bold=True).render(
            "TAP検知!!" if lamp_on else f"TAP: {team.monitor_taps}",
            True,
            config.COLOR_BG if lamp_on else config.COLOR_TEXT_MUTED,
        )
        screen.blit(lamp_txt, (lamp_rect.centerx - lamp_txt.get_width() // 2, lamp_rect.centery - lamp_txt.get_height() // 2))

        self._draw_button(
            screen,
            pygame.Rect(rect.right - 98, rect.top + 12, 82, 34),
            "校正",
            lambda tid=team_id: self.calibrate_sensors(team_id=tid),
            bg=(34, 68, 56),
            border=config.COLOR_GREEN,
            font_size=13,
        )

        graph_rect = pygame.Rect(rect.left + 16, rect.top + 68, rect.width - 32, 132)
        pygame.draw.rect(screen, (18, 22, 34), graph_rect, border_radius=10)

        vib_thr = ts["vib_threshold"]
        vib_max = ts["vib_max_delta"]
        y_scale_max = max(1400.0, vib_max * 1.25, team.recent_vib_max * 1.15)

        for frac in (0.25, 0.5, 0.75):
            gy = int(graph_rect.bottom - graph_rect.height * frac)
            pygame.draw.line(screen, (34, 40, 58), (graph_rect.left + 4, gy), (graph_rect.right - 4, gy), 1)

        for val, col, lbl in (
            (vib_thr, config.COLOR_YELLOW, f"しきい値 {int(vib_thr)}"),
            (vib_max, config.COLOR_ORANGE, f"強さMAX {int(vib_max)}"),
        ):
            y_pos = int(graph_rect.bottom - min(1.0, val / y_scale_max) * (graph_rect.height - 8) - 4)
            pygame.draw.line(screen, col, (graph_rect.left + 4, y_pos), (graph_rect.right - 4, y_pos), 2)
            lsurf = get_font(11, bold=True).render(lbl, True, col)
            screen.blit(lsurf, (graph_rect.right - lsurf.get_width() - 8, max(graph_rect.top + 2, y_pos - 15)))

        hist = list(team.vib_history)
        if len(hist) >= 2:
            pts = []
            step_x = (graph_rect.width - 8) / (len(hist) - 1)
            for i, v in enumerate(hist):
                px = graph_rect.left + 4 + i * step_x
                py = graph_rect.bottom - 4 - min(1.0, max(0.0, v / y_scale_max)) * (graph_rect.height - 8)
                pts.append((px, py))
            pygame.draw.lines(screen, tcol["light"], False, pts, 2)

        pygame.draw.rect(screen, config.COLOR_PANEL_BORDER, graph_rect, width=1, border_radius=10)

        s_lbl, _ = tap_strength_label(team.last_tap_power)
        vib_info = (
            f"振動 vibDelta: 現在 {int(team.vib_delta_peak)}  |  直近ピーク {int(team.recent_vib_max)}  |  "
            f"強さ {s_lbl}({team.last_tap_power}%)"
        )
        screen.blit(get_font(12, bold=True).render(vib_info, True, config.COLOR_TEXT_MAIN), (graph_rect.left + 10, graph_rect.top + 6))

        mic_y = graph_rect.bottom + 14
        tier = team.tier_with(x2_thr, x3_thr)
        ccol = cheer_color(tier)
        mic_title = get_font(13, bold=True).render(
            f"マイク(A1): {int(team.smooth_mic)} / 1000   (生値 micP2P: {team.mic_raw_p2p})", True, config.COLOR_TEXT_MAIN
        )
        screen.blit(mic_title, (rect.left + 16, mic_y + 1))

        mult_surf = get_font(14, bold=True).render(f"×{team.multiplier_with(x2_thr, x3_thr)} {cheer_label(tier)}", True, ccol)
        screen.blit(mult_surf, (rect.right - mult_surf.get_width() - 16, mic_y))

        bar_rect = pygame.Rect(rect.left + 16, mic_y + 26, rect.width - 32, 26)
        pygame.draw.rect(screen, (18, 22, 34), bar_rect, border_radius=8)
        fill_w = int((bar_rect.width - 6) * max(0.0, min(1.0, team.smooth_mic / config.MIC_LEVEL_MAX)))
        if fill_w > 0:
            pygame.draw.rect(screen, ccol, pygame.Rect(bar_rect.left + 3, bar_rect.top + 3, fill_w, bar_rect.height - 6), border_radius=6)

        for thr_val, lbl in ((x2_thr, "x2/発声"), (x3_thr, "x3")):
            tx = bar_rect.left + int((thr_val / config.MIC_LEVEL_MAX) * bar_rect.width)
            pygame.draw.line(screen, config.COLOR_TEXT_MAIN, (tx, bar_rect.top - 4), (tx, bar_rect.bottom + 4), 2)
            tl = get_font(11, bold=True).render(lbl, True, config.COLOR_TEXT_MAIN)
            screen.blit(tl, (tx - tl.get_width() // 2, bar_rect.bottom + 4))

        pygame.draw.rect(screen, config.COLOR_PANEL_BORDER, bar_rect, width=1, border_radius=8)
        hint = get_font(12).render(
            "※ 梁を叩いて波形が黄線(しきい値)を超え、静止時は下回るように下で調整してください",
            True,
            config.COLOR_TEXT_MUTED,
        )
        screen.blit(hint, (rect.left + 16, rect.bottom - 26))

    def _draw_threshold_tuning_panel(self, screen: pygame.Surface, rect: pygame.Rect) -> None:
        pygame.draw.rect(screen, config.COLOR_PANEL, rect, border_radius=16)
        panel_accent = config.COLOR_GOLD if self.tune_target == 0 else config.TEAM_COLORS[self.tune_target]["primary"]
        pygame.draw.rect(screen, panel_accent, rect, width=2, border_radius=16)

        tab_y = rect.top + 10
        tabs = [
            (1, "赤 (tontonsumo_1)", config.TEAM_COLORS[1]["primary"], (92, 34, 40)),
            (2, "青 (tontonsumo_2)", config.TEAM_COLORS[2]["primary"], (30, 56, 102)),
            (0, "両チーム同時", config.COLOR_GOLD, (78, 64, 28)),
        ]
        tx = rect.left + 18
        for tid, tlabel, tborder, tbg in tabs:
            tw = 186 if tid != 0 else 140
            active = self.tune_target == tid
            self._draw_button(
                screen,
                pygame.Rect(tx, tab_y, tw, 34),
                tlabel,
                lambda t=tid: self.set_tune_target(t),
                bg=tbg if active else (24, 28, 42),
                border=tborder if active else config.COLOR_PANEL_BORDER,
                text_color=config.COLOR_TEXT_MAIN if active else config.COLOR_TEXT_MUTED,
                font_size=14,
                bold=active,
            )
            tx += tw + 10

        if self.tune_target in (1, 2):
            other_short = config.TEAM_COLORS[2 if self.tune_target == 1 else 1]["short"]
            self._draw_button(
                screen,
                pygame.Rect(rect.right - 436, tab_y, 134, 34),
                f"{other_short}へコピー",
                self.copy_settings_to_other_team,
                bg=(38, 48, 70),
                border=config.COLOR_PANEL_BORDER,
                font_size=13,
            )

        self._draw_button(
            screen,
            pygame.Rect(rect.right - 292, tab_y, 126, 34),
            "初期値に戻す",
            self.reset_settings_default,
            bg=(52, 42, 48),
            border=(180, 110, 110),
            font_size=13,
        )
        self._draw_button(
            screen,
            pygame.Rect(rect.right - 156, tab_y, 138, 34),
            "Arduinoへ再送信",
            lambda: (self.push_settings_to_arduino(), self.show_toast("両台へ最新設定を再送信しました！", 1.5)),
            bg=(36, 62, 92),
            border=config.TEAM_COLORS[2]["primary"],
            font_size=13,
        )

        controls = [
            ("vib_threshold", "振動 最小しきい値", "", 20, 40, 2000, config.COLOR_YELLOW, True, "静止ノイズより大きく設定"),
            ("vib_max_delta", "振動 強さMAX上限", "", 50, 200, 3500, config.COLOR_ORANGE, True, "強タップ時のピークに合わせる"),
            ("tap_cooldown_ms", "連打クールダウン", "ms", 10, 40, 400, config.TEAM_COLORS[1]["light"], True, "二重検知するなら増やす"),
            ("mic_threshold_x2", "マイク 掛け声/応援ライン", "", 25, 80, 850, config.COLOR_YELLOW, False, "掛け声検知＆応援の境目"),
            ("mic_threshold_x3", "マイク 全力(×3)ライン", "", 25, 150, 980, config.COLOR_ORANGE, False, "全力シャウトの目安"),
            ("mic_max_raw_p2p", "マイク 生値MAX (micP2P)", "", 100, 300, 3800, config.COLOR_GREEN, True, "叫んだ時のmicP2Pに合わせる"),
        ]

        cols = 3
        cell_w = (rect.width - 36 - 24) // cols
        cell_h = 86
        for idx, (key, label, unit, step, min_v, max_v, accent, sync_ble, help_txt) in enumerate(controls):
            col_i = idx % cols
            row_i = idx // cols
            cx = rect.left + 18 + col_i * (cell_w + 12)
            cy = rect.top + 52 + row_i * (cell_h + 10)
            cell = pygame.Rect(cx, cy, cell_w, cell_h)

            pygame.draw.rect(screen, (22, 26, 40), cell, border_radius=12)
            pygame.draw.rect(screen, config.COLOR_PANEL_BORDER, cell, width=1, border_radius=12)

            screen.blit(get_font(14, bold=True).render(label, True, accent), (cell.left + 12, cell.top + 6))
            screen.blit(get_font(11).render(help_txt, True, config.COLOR_TEXT_MUTED), (cell.left + 12, cell.top + 25))

            btn_y = cell.top + 46
            self._draw_button(
                screen,
                pygame.Rect(cell.left + 12, btn_y, 62, 30),
                f"-{step}",
                lambda k=key, d=-step, mn=min_v, mx=max_v, sb=sync_ble: self.adjust_setting(k, d, mn, mx, sb),
                font_size=14,
            )

            if self.tune_target == 0:
                v1 = int(self.team_settings[1][key])
                v2 = int(self.team_settings[2][key])
                val_str = f"{v1}{unit}" if v1 == v2 else f"{v1} / {v2}"
                val_size = 20 if v1 == v2 else 17
            else:
                val_str = f"{int(self.team_settings[self.tune_target][key])}{unit}"
                val_size = 21

            val_s = get_font(val_size, bold=True).render(val_str, True, config.COLOR_TEXT_MAIN)
            screen.blit(val_s, (cell.centerx - val_s.get_width() // 2, btn_y + (30 - val_s.get_height()) // 2))

            self._draw_button(
                screen,
                pygame.Rect(cell.right - 74, btn_y, 62, 30),
                f"+{step}",
                lambda k=key, d=step, mn=min_v, mx=max_v, sb=sync_ble: self.adjust_setting(k, d, mn, mx, sb),
                font_size=14,
            )

        # 音量設定バー（設定画面下段）
        audio_rect = pygame.Rect(rect.left + 18, rect.top + 246, rect.width - 36, 66)
        pygame.draw.rect(screen, (20, 26, 42), audio_rect, border_radius=12)
        pygame.draw.rect(screen, config.COLOR_CYAN, audio_rect, width=1, border_radius=12)

        audio_specs = [
            ("beat_volume", "リズム音 (ピッピッピ)", "beat_strong", config.COLOR_GOLD, audio_rect.left + 14),
            ("se_volume", "効果音 (太鼓・掛け声・必殺)", "tap_strong", config.COLOR_CYAN, audio_rect.left + 530),
        ]
        for akey, alabel, test_snd, acol, ax in audio_specs:
            val = int(self.audio_settings.get(akey, 100.0))
            screen.blit(get_font(13, bold=True).render(alabel, True, acol), (ax, audio_rect.top + 6))
            by = audio_rect.top + 28
            self._draw_button(
                screen,
                pygame.Rect(ax, by, 54, 28),
                "-10%",
                lambda k=akey, ts=test_snd: self.adjust_audio_setting(k, -10.0, ts),
                font_size=13,
            )
            bar_r = pygame.Rect(ax + 62, by + 6, 130, 16)
            pygame.draw.rect(screen, (14, 18, 30), bar_r, border_radius=8)
            fw = int((bar_r.width - 4) * max(0.0, min(1.0, val / 100.0)))
            if fw > 0:
                pygame.draw.rect(screen, acol if not self.sound.muted else config.COLOR_TEXT_MUTED, (bar_r.left + 2, bar_r.top + 2, fw, bar_r.height - 4), border_radius=6)
            pygame.draw.rect(screen, config.COLOR_PANEL_BORDER, bar_r, 1, border_radius=8)

            vs = get_font(16, bold=True).render(f"{val:3d}%", True, config.COLOR_TEXT_MAIN)
            screen.blit(vs, (ax + 200, by + (28 - vs.get_height()) // 2))
            self._draw_button(
                screen,
                pygame.Rect(ax + 256, by, 54, 28),
                "+10%",
                lambda k=akey, ts=test_snd: self.adjust_audio_setting(k, 10.0, ts),
                font_size=13,
            )
            self._draw_button(
                screen,
                pygame.Rect(ax + 318, by, 68, 28),
                "試聴",
                lambda ts=test_snd: self.sound.play(ts),
                bg=(34, 48, 70),
                border=acol,
                font_size=13,
            )

        mute_lbl = "ミュート中" if self.sound.muted else "音声 ON"
        mute_bg = (88, 34, 38) if self.sound.muted else (28, 66, 52)
        mute_bd = config.COLOR_RED_WARN if self.sound.muted else config.COLOR_GREEN
        self._draw_button(
            screen,
            pygame.Rect(audio_rect.right - 134, audio_rect.top + 18, 120, 32),
            mute_lbl,
            self.toggle_mute,
            bg=mute_bg,
            border=mute_bd,
            font_size=14,
        )

    # =========================================================
    # 9. 画面 3: 3D 対戦ゲーム画面（キーボード / Arduino 2台共通）
    # =========================================================
    def _add_dohyo_stage_3d(self, by: float, tilt: Vec3, with_pillars: bool = True) -> None:
        r = self.renderer
        r.add_box((0.0, -0.85 + by, 0.0), (10.2, 1.2, 6.8), (146, 98, 56), rot=tilt, outline=(88, 54, 28))
        r.add_box((0.0, -0.08 + by, 0.0), (8.8, 0.42, 5.8), (192, 152, 96), rot=tilt, outline=(126, 94, 52))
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
        ring_col = (240, 178, 72) if self.is_climax else (194, 150, 74)
        r.add_ring_3d((0.0, 0.27 + by, 0.0), 3.62, ring_col, segments=32, width=6, z_bias=-0.12)
        r.add_ring_3d((0.0, 0.28 + by, 0.0), 3.74, (130, 96, 42), segments=32, width=3, z_bias=-0.10)

        for ox in (-0.42, 0.42):
            r.add_line((ox, 0.28 + by, -0.75), (ox, 0.28 + by, 0.75), (250, 248, 240), width=4, z_bias=-0.15)
        r.add_line((-3.25, 0.28 + by, -1.1), (-3.25, 0.28 + by, 1.1), config.TEAM_COLORS[1]["primary"], width=4, z_bias=-0.15)
        r.add_line((3.25, 0.28 + by, -1.1), (3.25, 0.28 + by, 1.1), config.TEAM_COLORS[2]["primary"], width=4, z_bias=-0.15)

        if with_pillars:
            pillar_coords = [
                (-4.4, -2.7, config.TEAM_COLORS[1]["primary"]),
                (4.4, -2.7, config.TEAM_COLORS[2]["primary"]),
                (-4.4, 2.7, (238, 238, 238)),
                (4.4, 2.7, (44, 48, 60)),
            ]
            for px, pz, tassel_col in pillar_coords:
                r.add_box((px, 1.2 + by, pz), (0.28, 3.2, 0.28), (112, 72, 42), outline=(66, 40, 22))
                r.add_box((px, 2.75 + by, pz), (0.42, 0.22, 0.42), tassel_col, outline=(40, 40, 48))

    def _build_3d_scene(self) -> None:
        r = self.renderer
        r.set_viewport_center(config.WINDOW_WIDTH * 0.5, config.WINDOW_HEIGHT * 0.40)
        r.begin_frame()

        clash_x = (self.display_position / config.DOHYO_LIMIT) * 3.1
        orbit = (
            math.sin(self.finish_timer * 1.1) * 2.2
            if self.phase == "FINISHED"
            else math.sin(self.anim_time * 0.45) * 0.45
        )
        sx = random.uniform(-self.cam_shake, self.cam_shake) if self.cam_shake > 0.01 else 0.0
        sy = random.uniform(-self.cam_shake, self.cam_shake) if self.cam_shake > 0.01 else 0.0

        cam_pos = (
            clash_x * 0.45 + orbit + sx,
            5.4 - self.cam_zoom * 0.45 + sy,
            11.8 - self.cam_zoom * 1.35,
        )
        cam_target = (clash_x * 0.55, 1.05, 0.0)
        r.set_camera(cam_pos, cam_target)

        by = -self.dohyo_bounce * 0.35
        tilt = (0.0, 0.0, self.dohyo_tilt)
        self._add_dohyo_stage_3d(by=by, tilt=tilt, with_pillars=True)

        if self.beat_pulse > 0.05:
            pulse_r = 3.85 + (1.0 - self.beat_pulse) * 0.9
            pcol = config.COLOR_ORANGE if self.is_climax else config.COLOR_GOLD
            r.add_ring_3d((0.0, 0.22 + by, 0.0), pulse_r, pcol, segments=28, width=2, z_bias=-0.05)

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
        demo: bool = False,
    ) -> None:
        r = self.renderer
        t = self.teams[team_id]
        st = config.TEAM_COLORS[team_id]

        hop_y = 0.0
        if not demo and t.hop_timer > 0.0:
            hop_y = math.sin((t.hop_timer / 0.22) * math.pi) * 0.58 * t.hop_power
        idle_bob = (
            self.beat_pulse * 0.08
            if (not demo and self.phase == "FIGHTING")
            else math.sin(self.anim_time * 3.0 + team_id) * 0.04
        )
        crouch_drop = 0.0 if demo else t.crouch_guard * 0.26

        fall_y = 0.0
        fall_rot_z = 0.0
        if fall > 0.0:
            fall_y = math.sin(fall * math.pi) * 1.4 - (fall * fall) * 1.9
            fall_rot_z = -facing * fall * 1.85

        is_winner_pose = (not demo and self.phase == "FINISHED" and self.winner == team_id)
        if is_winner_pose:
            hop_y += abs(math.sin(self.finish_timer * 6.5)) * 0.35

        is_burst_atk = (not demo and self.burst is not None and self.burst.attacker_id == team_id)
        scale = 1.12 if is_burst_atk else 1.0

        base_y = ground_y + hop_y + idle_bob - crouch_drop + fall_y
        lunge = 0.0 if demo else t.lunge
        recoil = 0.0 if demo else t.hurt_recoil
        lean = facing * (-0.18 - lunge * 0.24 + recoil * 0.32) + fall_rot_z
        body_rot = (0.0, 0.0, lean)

        if not demo and fall <= 0.01:
            if is_burst_atk:
                pulse = math.sin(self.anim_time * 14) * 0.12
                r.add_ring_3d((x, ground_y + 0.06, z), 1.05 + pulse, st["primary"], 20, 5)
                r.add_ring_3d((x, ground_y + 0.12, z), 1.28 - pulse * 0.6, config.COLOR_GOLD, 20, 3)
            elif t.charge_ready:
                r.add_ring_3d((x, ground_y + 0.06, z), 0.85 + math.sin(self.anim_time * 10) * 0.08, config.COLOR_GOLD, 16, 4)
            if t.voice_flash_timer > 0.0:
                r.add_ring_3d((x, ground_y + 0.10, z), 1.08, config.COLOR_CYAN, 16, 3)

        # 両脚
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

        # まわし
        waist_y = base_y + 0.64 * scale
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

        # 胴体
        torso_y = base_y + 1.24 * scale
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

        # 両腕
        arm_punch = 0.0 if demo else t.arm_punch
        arm_reach = (0.48 + arm_punch * 0.42) * scale
        for idx, side_z in enumerate((-0.56 * scale, 0.56 * scale)):
            if is_winner_pose:
                ax = x + facing * 0.15
                ay = torso_y + 0.62 * scale
                arot = (0.0, 0.0, facing * -0.45)
            elif not demo and t.crouch_guard > 0.1:
                ax = x + facing * 0.42 * scale
                ay = torso_y - 0.10 * scale
                arot = (0.0, 0.0, 0.0)
            else:
                punch_alt = arm_reach if (idx == 0 or arm_punch > 0.3) else arm_reach * 0.72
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

        # 頭部＋鉢巻＋ちょんまげ＋表情
        head_x = x + facing * (0.14 + lunge * 0.08) * scale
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
        r.add_cylinder(
            (head_x, head_y + 0.12 * scale, z),
            radius_top=0.36 * scale,
            radius_bot=0.36 * scale,
            height=0.11 * scale,
            segments=10,
            color=st["primary"],
            rot=body_rot,
        )
        r.add_box(
            (head_x + facing * 0.08 * scale, head_y + 0.34 * scale, z),
            (0.26 * scale, 0.14 * scale, 0.16 * scale),
            (28, 26, 32),
            rot=body_rot,
        )
        face_x = head_x + facing * 0.27 * scale
        for ez in (-0.11 * scale, 0.11 * scale):
            r.add_sphere_dot((face_x, head_y + 0.03 * scale, z + ez + 0.06), 0.045 * scale, (26, 22, 24), z_bias=-0.18)
        r.add_sphere_dot((face_x + facing * 0.02, head_y - 0.10 * scale, z + 0.08), 0.055 * scale, (190, 82, 76), z_bias=-0.18)

        if not demo and t.crouch_guard > 0.25:
            sx = x + facing * 0.85
            r.add_line((sx, base_y + 0.2, z - 0.8), (sx, base_y + 2.1, z - 0.8), config.COLOR_CYAN, 4, -0.25)
            r.add_line((sx, base_y + 0.2, z + 0.8), (sx, base_y + 2.1, z + 0.8), config.COLOR_CYAN, 4, -0.25)
            r.add_line((sx, base_y + 2.1, z - 0.8), (sx, base_y + 2.1, z + 0.8), config.COLOR_CYAN, 4, -0.25)
            r.add_line((sx, base_y + 0.2, z - 0.8), (sx, base_y + 0.2, z + 0.8), config.COLOR_CYAN, 4, -0.25)

    def _draw_game_screen(self, screen: pygame.Surface) -> None:
        self._draw_gradient_bg(screen, climax=self.is_climax)
        self._build_3d_scene()
        self.renderer.flush(screen)

        self._draw_burst_banner(screen)
        self._draw_game_top_hud(screen)
        self._draw_team_judge_popups(screen)
        self._draw_rhythm_bar(screen)
        self._draw_game_bottom_panels(screen)
        self._draw_banners(screen)
        self._draw_phase_overlays(screen)

    def _draw_burst_banner(self, screen: pygame.Surface) -> None:
        """どすこいバースト中、どちらのチームの必殺技かを画面上部＋サイド枠で明確に強調"""
        if self.burst is None or self.phase != "FIGHTING":
            return
        b = self.burst
        atk_id = b.attacker_id
        def_id = b.defender_id
        atk_st = config.TEAM_COLORS[atk_id]
        def_st = config.TEAM_COLORS[def_id]
        pulse = 0.5 + 0.5 * math.sin(self.anim_time * 14.0)

        # 攻撃側チームの画面端にチームカラーの強調ラインを描画
        edge_w = 10
        edge_x = 0 if atk_id == 1 else config.WINDOW_WIDTH - edge_w
        edge_col = atk_st["light"] if pulse > 0.5 else atk_st["primary"]
        pygame.draw.rect(screen, edge_col, (edge_x, 102, edge_w, config.WINDOW_HEIGHT - 102))

        # 画面中央上部にチームカラーの特大バナー
        bw, bh = 680, 56
        bx = config.WINDOW_WIDTH // 2 - bw // 2
        by = 108
        rect = pygame.Rect(bx, by, bw, bh)
        fill_col = (140, 26, 34) if atk_id == 1 else (22, 60, 140)
        border_col = config.COLOR_GOLD if pulse > 0.45 else atk_st["light"]
        pygame.draw.rect(screen, fill_col, rect, border_radius=14)
        pygame.draw.rect(screen, border_col, rect, 4, border_radius=14)

        arrow = "←←" if atk_id == 1 else "→→"
        title = f"{arrow} {atk_st['name']} の どすこいバースト!! {arrow}"
        ts = get_font(22, bold=True).render(title, True, config.COLOR_TEXT_MAIN)
        screen.blit(ts, (rect.centerx - ts.get_width() // 2, rect.top + 5))

        sub = f"攻撃({atk_st['short']}): ドン・ドン・休み・ドーン(+声)   ｜   防御({def_st['short']}): 休み→弱ドン+短声"
        ss = get_font(12, bold=True).render(sub, True, config.COLOR_GOLD)
        screen.blit(ss, (rect.centerx - ss.get_width() // 2, rect.top + 35))

    def _draw_game_top_hud(self, screen: pygame.Surface) -> None:
        pygame.draw.rect(screen, (14, 18, 30), (0, 0, config.WINDOW_WIDTH, 102))
        pygame.draw.line(screen, config.COLOR_PANEL_BORDER, (0, 102), (config.WINDOW_WIDTH, 102), 2)

        # ホームへ戻る＆設定・音量調整ボタン
        self._draw_button(
            screen, pygame.Rect(14, 12, 86, 32), "← ホーム", lambda: self.switch_screen("HOME"), font_size=13
        )
        self._draw_button(
            screen,
            pygame.Rect(14, 52, 86, 32),
            "センサ/音量" if self.is_ble_game else "設定・音量",
            lambda: self.switch_screen("MONITOR"),
            bg=(30, 62, 52),
            border=config.COLOR_GREEN,
            font_size=12,
        )

        # 中央タイマー＆大一番表示
        rem = self.remaining_sec
        timer_col = config.COLOR_ORANGE if self.is_climax else config.COLOR_GOLD
        t_surf = get_font(34, bold=True).render(f"{rem:04.1f}s", True, timer_col)
        screen.blit(t_surf, (config.WINDOW_WIDTH // 2 - t_surf.get_width() // 2, 6))

        sub_txt = (
            "大一番!! 必殺ゲージ1.5倍!!"
            if self.is_climax
            else f"BPM {int(config.BPM)}  |  {'Arduino 2台 BLE対戦' if self.is_ble_game else 'キーボード 3D対戦'}"
        )
        sub_col = config.COLOR_ORANGE if self.is_climax else config.COLOR_TEXT_MUTED
        sub_surf = get_font(13, bold=self.is_climax).render(sub_txt, True, sub_col)
        screen.blit(sub_surf, (config.WINDOW_WIDTH // 2 - sub_surf.get_width() // 2, 44))

        # 土俵押し合いゲージ
        gr = pygame.Rect(380, 66, config.WINDOW_WIDTH - 760, 24)
        pygame.draw.rect(screen, (30, 36, 54), gr, border_radius=12)
        ratio = max(0.0, min(1.0, (self.display_position + config.DOHYO_LIMIT) / (2.0 * config.DOHYO_LIMIT)))
        mx = int(gr.left + ratio * gr.width)
        cx = gr.centerx
        if mx > cx:
            pygame.draw.rect(screen, config.TEAM_COLORS[1]["primary"], (cx, gr.top + 3, mx - cx, gr.height - 6), border_radius=6)
        elif mx < cx:
            pygame.draw.rect(screen, config.TEAM_COLORS[2]["primary"], (mx, gr.top + 3, cx - mx, gr.height - 6), border_radius=6)
        pygame.draw.rect(screen, config.COLOR_PANEL_BORDER, gr, 2, border_radius=12)
        pygame.draw.line(screen, config.COLOR_TEXT_MAIN, (cx, gr.top - 3), (cx, gr.bottom + 3), 2)
        pygame.draw.circle(screen, config.COLOR_GOLD, (mx, gr.centery), 9)

        # 左右チームバッジ（接続状態＋シンクロ率）
        badge_specs = ((1, pygame.Rect(110, 12, 256, 78)), (2, pygame.Rect(config.WINDOW_WIDTH - 270, 12, 256, 78)))
        for tid, rect in badge_specs:
            t = self.teams[tid]
            st = config.TEAM_COLORS[tid]
            is_atk = (self.burst is not None and self.phase == "FIGHTING" and self.burst.attacker_id == tid)
            is_def = (self.burst is not None and self.phase == "FIGHTING" and self.burst.defender_id == tid)
            bg_col = st["dark"] if is_atk else config.COLOR_PANEL
            b_col = config.COLOR_GOLD if is_atk else (config.COLOR_CYAN if is_def else st["primary"])
            b_w = 4 if is_atk else (3 if is_def else 2)
            pygame.draw.rect(screen, bg_col, rect, border_radius=12)
            pygame.draw.rect(screen, b_col, rect, b_w, border_radius=12)
            screen.blit(get_font(16, bold=True).render(st["name"], True, config.COLOR_TEXT_MAIN), (rect.left + 10, rect.top + 9))

            if is_atk:
                s_surf = get_font(14, bold=True).render("★ バースト攻撃!!", True, config.COLOR_GOLD)
            elif is_def:
                s_surf = get_font(14, bold=True).render("◆ 踏ん張り防御", True, config.COLOR_CYAN)
            else:
                sync_str = f"シンクロ {t.sync_rate_pct:3d}%"
                scol = config.COLOR_GOLD if t.sync_rate_pct >= 70 else (config.COLOR_GREEN if t.sync_rate_pct >= 40 else config.COLOR_TEXT_MUTED)
                s_surf = get_font(15, bold=True).render(sync_str, True, scol)
            screen.blit(s_surf, (rect.right - s_surf.get_width() - 10, rect.top + 10))

            if not self.is_ble_game:
                dot_col, st_txt = config.COLOR_GOLD, "MOCK : キーボード"
            else:
                dot_col = config.COLOR_GREEN if t.ble_status == "connected" else config.COLOR_ORANGE
                st_txt = f"{t.ble_status.upper()}: {t.ble_detail}"
            pygame.draw.circle(screen, dot_col, (rect.left + 16, rect.top + 56), 5)
            screen.blit(get_font(12).render(st_txt[:24], True, config.COLOR_TEXT_MUTED), (rect.left + 28, rect.top + 48))

    def _draw_rhythm_bar(self, screen: pygame.Surface) -> None:
        """チームごと（左:赤チーム / 右:青チーム）の太鼓の達人風リズムバーを描画"""
        bar_w = 588
        bar_h = 64
        bar_y = config.WINDOW_HEIGHT - 210
        bar_specs = (
            (1, pygame.Rect(24, bar_y, bar_w, bar_h)),
            (2, pygame.Rect(config.WINDOW_WIDTH - 24 - bar_w, bar_y, bar_w, bar_h)),
        )
        base_t = self.song_time if self.phase in ("COUNTDOWN", "FIGHTING") else self.anim_time
        cur_b = int(math.floor(base_t / config.BEAT_SEC))
        px_per_sec = 215.0
        good_w = int(config.GOOD_WINDOW_SEC * px_per_sec * 2)
        perf_w = int(config.PERFECT_WINDOW_SEC * px_per_sec * 2)
        pulse = 0.5 + 0.5 * math.sin(self.anim_time * 14.0)

        for tid, bar in bar_specs:
            t = self.teams[tid]
            st = config.TEAM_COLORS[tid]
            is_burst = (self.burst is not None and self.phase == "FIGHTING")
            is_atk = is_burst and (self.burst.attacker_id == tid)
            is_def = is_burst and (self.burst.defender_id == tid)

            fx_active = t.rhythm_fx_timer > 0.0 and bool(t.rhythm_fx_grade)
            fx_prog = (1.0 - (t.rhythm_fx_timer / max(0.01, t.rhythm_fx_max_time))) if fx_active else 1.0
            fx_is_miss = fx_active and t.rhythm_fx_grade in ("MISS", "SPAM", "BURST_NG")
            fx_is_great = fx_active and t.rhythm_fx_grade in ("SYNC", "PERFECT", "BURST_OK", "GUARD_OK")
            fx_is_good = fx_active and t.rhythm_fx_grade == "GOOD"

            # バー背景・枠色（成功・失敗のフラッシュ＆バースト強調）
            if fx_is_miss and fx_prog < 0.45:
                bg_col = (54, 18, 22)
                border_col = config.COLOR_RED_WARN
                border_w = 3
            elif is_atk:
                bg_col = (56, 18, 24) if tid == 1 else (16, 30, 62)
                border_col = config.COLOR_GOLD if pulse > 0.5 else st["light"]
                border_w = 4
            elif is_def:
                bg_col = (14, 34, 46)
                border_col = config.COLOR_CYAN
                border_w = 3
            elif t.charge_ready:
                bg_col = (34, 30, 20)
                border_col = config.COLOR_GOLD
                border_w = 3
            else:
                bg_col = (18, 22, 36)
                border_col = st["primary"]
                border_w = 2

            pygame.draw.rect(screen, bg_col, bar, border_radius=14)
            pygame.draw.rect(screen, border_col, bar, border_w, border_radius=14)

            # 中央の判定ゾーン＆太鼓の達人風ターゲット丸枠
            shake_x = int(math.sin(fx_prog * 38.0) * 5 * (1.0 - fx_prog)) if fx_is_miss else 0
            hit_x = bar.centerx
            ring_x = hit_x + shake_x
            ring_y = bar.centery

            good_col = (64, 38, 44) if (is_atk and tid == 1) else ((30, 48, 80) if (is_atk and tid == 2) else (34, 44, 68))
            perf_col = (68, 58, 28)
            pygame.draw.rect(screen, good_col, (hit_x - good_w // 2, bar.top + 6, good_w, bar.height - 12), border_radius=8)
            pygame.draw.rect(screen, perf_col, (hit_x - perf_w // 2, bar.top + 6, perf_w, bar.height - 12), border_radius=6)
            pygame.draw.line(screen, (110, 120, 146), (hit_x, bar.top + 4), (hit_x, bar.bottom - 4), 1)

            # ターゲット枠（二重丸：ここに合わせて叩く！）
            target_r = 22
            if fx_is_great and fx_prog < 0.40:
                pygame.draw.circle(screen, t.rhythm_fx_color, (ring_x, ring_y), target_r)
            elif fx_is_good and fx_prog < 0.35:
                pygame.draw.circle(screen, (36, 98, 118), (ring_x, ring_y), target_r)
            elif fx_is_miss and fx_prog < 0.40:
                pygame.draw.circle(screen, (92, 24, 28), (ring_x, ring_y), target_r)
            else:
                pygame.draw.circle(screen, (26, 32, 48), (ring_x, ring_y), target_r)

            target_bd = (
                t.rhythm_fx_color
                if (fx_active and fx_prog < 0.65)
                else (config.COLOR_GOLD if t.charge_ready else (210, 214, 228))
            )
            pygame.draw.circle(screen, target_bd, (ring_x, ring_y), target_r, 3)
            pygame.draw.circle(screen, (140, 148, 170), (ring_x, ring_y), target_r - 5, 1)

            # チーム別のヘッダーラベル（バーのすぐ上）
            if is_atk:
                tag_txt = f"★ {st['short']} バースト攻撃!!"
                tag_bg = st["primary"]
                tag_fg = config.COLOR_TEXT_MAIN
                guide_txt = "ドン・ドン・休み・ドーン(+声)"
                guide_col = config.COLOR_GOLD
            elif is_def:
                tag_txt = f"◆ {st['short']} 踏ん張り防御"
                tag_bg = config.COLOR_CYAN
                tag_fg = (14, 22, 32)
                guide_txt = "3拍目「休み」→ 4拍目「弱ドン+短声」!"
                guide_col = config.COLOR_CYAN
            elif t.charge_ready:
                tag_txt = f"{st['short']} リズム"
                tag_bg = st["primary"]
                tag_fg = config.COLOR_TEXT_MAIN
                guide_txt = "★ ため完了! 次の一撃で威力1.55倍 & ゲージ2倍!"
                guide_col = config.COLOR_GOLD
            else:
                tag_txt = f"{st['short']} リズム"
                tag_bg = st["primary"]
                tag_fg = config.COLOR_TEXT_MAIN
                guide_txt = "丸枠に合わせて「ドン！」+「ヨイショ！」 (1拍休み＝ため)"
                guide_col = (218, 226, 244)

            tag_surf = get_font(12, bold=True).render(tag_txt, True, tag_fg)
            tag_rect = pygame.Rect(bar.left + 4, bar.top - 24, tag_surf.get_width() + 14, 20)
            pygame.draw.rect(screen, tag_bg, tag_rect, border_radius=6)
            screen.blit(tag_surf, (tag_rect.left + 7, tag_rect.top + 2))

            gs = get_font(12, bold=(is_burst or t.charge_ready)).render(guide_txt, True, guide_col)
            gs_bg = pygame.Rect(tag_rect.right + 4, bar.top - 24, gs.get_width() + 12, 20)
            pygame.draw.rect(screen, (16, 20, 32), gs_bg, border_radius=6)
            screen.blit(gs, (gs_bg.left + 6, bar.top - 21))

            # ノーツ描画（チームごとに攻撃/防御/ため/判定結果スタンプを反映）
            for b_idx in range(cur_b - 2, cur_b + 5):
                dt_beat = (b_idx * config.BEAT_SEC) - base_t
                nx = int(hit_x + dt_beat * px_per_sec)
                if nx < bar.left + 20 or nx > bar.right - 20:
                    continue

                label = ""
                ncol = st["light"] if (b_idx % 4 != 0) else config.COLOR_GOLD
                rad = 13 if (b_idx % 4 != 0) else 15
                is_pill = False
                badge_char = ""
                badge_fg = (18, 22, 32)

                res = t.beat_results.get(b_idx) if self.phase == "FIGHTING" else None

                if is_atk and self.burst is not None:
                    step = b_idx - self.burst.start_beat
                    if step in (0, 1):
                        done = self.burst.step_status[step] == "ok"
                        label = "良!" if done else "ドン!"
                        ncol = config.COLOR_GREEN if done else st["light"]
                        rad = 16
                        is_pill = True
                    elif step == 2:
                        label, ncol, rad, is_pill = "休み", config.COLOR_RED_WARN, 15, True
                    elif step == 3:
                        label = "ドーン!!"
                        ncol = config.COLOR_GOLD if pulse > 0.5 else config.COLOR_ORANGE
                        rad = 19
                        is_pill = True
                elif is_def and self.burst is not None:
                    step = b_idx - self.burst.start_beat
                    if step in (0, 1):
                        ncol = config.COLOR_TEXT_MUTED
                        rad = 9
                    elif step == 2:
                        label, ncol, rad, is_pill = "休み!", config.COLOR_RED_WARN, 15, True
                    elif step == 3:
                        label = "良!防御" if self.burst.guard_succeeded else "弱+声!"
                        ncol = config.COLOR_GREEN if self.burst.guard_succeeded else config.COLOR_CYAN
                        rad = 18
                        is_pill = True
                elif res == "SYNC":
                    ncol, rad, badge_char = config.COLOR_GOLD, 16, "★"
                elif res == "PERFECT":
                    ncol, rad, badge_char = config.COLOR_GOLD, 15, "良"
                elif res == "GOOD":
                    ncol, rad, badge_char = config.COLOR_CYAN, 14, "可"
                elif res in ("MISS", "BURST_NG"):
                    ncol, rad, badge_char, badge_fg = config.COLOR_RED_WARN, 14, "×", config.COLOR_TEXT_MAIN
                else:
                    if t.charge_ready and b_idx >= cur_b:
                        label, ncol, rad, is_pill = "ため!", config.COLOR_GOLD, 15, True

                if is_pill:
                    ls = get_font(12, bold=True).render(label, True, (18, 22, 32))
                    pill_w = max(rad * 2 + 10, ls.get_width() + 14)
                    pill_h = 30
                    pr = pygame.Rect(nx - pill_w // 2, bar.centery - pill_h // 2, pill_w, pill_h)
                    pygame.draw.rect(screen, ncol, pr, border_radius=12)
                    pygame.draw.rect(screen, (20, 24, 38), pr, 2, border_radius=12)
                    screen.blit(ls, (nx - ls.get_width() // 2, bar.centery - ls.get_height() // 2))
                else:
                    pygame.draw.circle(screen, ncol, (nx, bar.centery), rad)
                    pygame.draw.circle(screen, (245, 246, 250) if not res else (20, 24, 38), (nx, bar.centery), rad, 2)
                    if badge_char:
                        bs = get_font(13, bold=True).render(badge_char, True, badge_fg)
                        screen.blit(bs, (nx - bs.get_width() // 2, bar.centery - bs.get_height() // 2))

            # 太鼓の達人風ヒットエフェクト（衝撃波リング・花火スパーク・打点マーカー・判定文字）
            if fx_active:
                # 実際の叩き位置（早すぎ/遅すぎの可視化マーカー）
                if t.rhythm_fx_timer > 0.14:
                    mk_x = max(bar.left + 12, min(bar.right - 12, hit_x + int(t.rhythm_fx_offset * px_per_sec)))
                    pygame.draw.line(screen, t.rhythm_fx_color, (mk_x, bar.top + 8), (mk_x, bar.bottom - 8), 3)
                    pygame.draw.circle(screen, t.rhythm_fx_color, (mk_x, bar.top + 10), 4)

                if fx_is_miss:
                    # 不可：ターゲット枠内に赤い×マーク
                    xr = 11
                    pygame.draw.line(screen, config.COLOR_RED_WARN, (ring_x - xr, ring_y - xr), (ring_x + xr, ring_y + xr), 4)
                    pygame.draw.line(screen, config.COLOR_RED_WARN, (ring_x + xr, ring_y - xr), (ring_x - xr, ring_y + xr), 4)
                else:
                    # 良 / 可：ターゲット枠から広がる光リング＆花火ドット
                    exp_r = int(target_r + fx_prog * 28)
                    exp_w = max(1, int(5 * (1.0 - fx_prog)))
                    pygame.draw.circle(screen, t.rhythm_fx_color, (ring_x, ring_y), exp_r, exp_w)
                    if fx_is_great:
                        outer_r = int(target_r + 6 + fx_prog * 40)
                        pygame.draw.circle(screen, config.COLOR_ORANGE if t.rhythm_fx_grade == "SYNC" else config.COLOR_GOLD, (ring_x, ring_y), outer_r, max(1, exp_w - 1))
                        # 8方向スパーク
                        for si in range(8):
                            ang = si * (math.tau / 8.0) + fx_prog * 0.6
                            dist = target_r + 4 + fx_prog * 32
                            sx = int(ring_x + math.cos(ang) * dist)
                            sy = int(ring_y + math.sin(ang) * dist)
                            sr_dot = max(1, int(4 * (1.0 - fx_prog)))
                            pygame.draw.circle(screen, config.COLOR_GOLD, (sx, sy), sr_dot)

                # 判定バッジ（「良!!」「可!」「不可」＋「ビタ/早い/遅い」）をターゲット枠の真上にポップ表示
                pop_y = bar.top - 56 - int(fx_prog * 10)
                lbl_s = get_font(17, bold=True).render(t.rhythm_fx_label, True, t.rhythm_fx_color)
                sub_s = get_font(12, bold=True).render(t.rhythm_fx_sub, True, config.COLOR_TEXT_MAIN) if t.rhythm_fx_sub else None
                pad_x = 12
                gap_w = 8 if sub_s else 0
                box_w = lbl_s.get_width() + (sub_s.get_width() if sub_s else 0) + pad_x * 2 + gap_w
                box_h = 26
                pop_rect = pygame.Rect(hit_x - box_w // 2, pop_y, box_w, box_h)
                pygame.draw.rect(screen, (14, 18, 30), pop_rect, border_radius=10)
                pygame.draw.rect(screen, t.rhythm_fx_color, pop_rect, 2, border_radius=10)
                screen.blit(lbl_s, (pop_rect.left + pad_x, pop_rect.centery - lbl_s.get_height() // 2))
                if sub_s:
                    screen.blit(sub_s, (pop_rect.left + pad_x + lbl_s.get_width() + gap_w, pop_rect.centery - sub_s.get_height() // 2))

    def _draw_game_bottom_panels(self, screen: pygame.Surface) -> None:
        panel_y = config.WINDOW_HEIGHT - 134
        panel_h = 120
        panel_w = 436
        for tid, px in ((1, 24), (2, config.WINDOW_WIDTH - 24 - panel_w)):
            t = self.teams[tid]
            st = config.TEAM_COLORS[tid]
            is_atk = (self.burst is not None and self.phase == "FIGHTING" and self.burst.attacker_id == tid)
            is_def = (self.burst is not None and self.phase == "FIGHTING" and self.burst.defender_id == tid)
            rect = pygame.Rect(px, panel_y, panel_w, panel_h)
            panel_bg = (48, 20, 28) if (is_atk and tid == 1) else ((18, 32, 60) if (is_atk and tid == 2) else config.COLOR_PANEL)
            panel_border = config.COLOR_GOLD if is_atk else (config.COLOR_CYAN if is_def else st["primary"])
            panel_bw = 4 if is_atk else (3 if is_def else 2)
            pygame.draw.rect(screen, panel_bg, rect, border_radius=14)
            pygame.draw.rect(screen, panel_border, rect, panel_bw, border_radius=14)

            screen.blit(get_font(14, bold=True).render("必殺ゲージ (ため2倍)", True, config.COLOR_TEXT_MAIN), (rect.left + 14, rect.top + 10))

            if is_atk:
                ch_s = get_font(14, bold=True).render("★ バースト攻撃中!!", True, config.COLOR_GOLD)
                screen.blit(ch_s, (rect.right - ch_s.get_width() - 14, rect.top + 10))
            elif is_def:
                df_s = get_font(14, bold=True).render("◆ 踏ん張り防御!!", True, config.COLOR_CYAN)
                screen.blit(df_s, (rect.right - df_s.get_width() - 14, rect.top + 10))
            elif t.charge_ready:
                ch_s = get_font(13, bold=True).render("★ ため完了 (x1.55 / ゲージ2倍)", True, config.COLOR_GOLD)
                screen.blit(ch_s, (rect.right - ch_s.get_width() - 14, rect.top + 10))
            elif t.voice_fatigued:
                fa_s = get_font(14, bold=True).render("⚠ 叫びっぱなし！息継ぎ！", True, config.COLOR_RED_WARN)
                screen.blit(fa_s, (rect.right - fa_s.get_width() - 14, rect.top + 10))

            seg_w = (panel_w - 28 - 16) // 3
            for i in range(3):
                sr = pygame.Rect(rect.left + 14 + i * (seg_w + 8), rect.top + 34, seg_w, 18)
                pygame.draw.rect(screen, (36, 42, 62), sr, border_radius=6)
                fill_frac = max(0.0, min(1.0, t.burst_gauge - i))
                if fill_frac > 0.0:
                    fc = config.COLOR_ORANGE if t.burst_gauge >= config.BURST_REQUIRED_GAUGE else config.COLOR_GOLD
                    pygame.draw.rect(screen, fc, (sr.left, sr.top, int(sr.width * fill_frac), sr.height), border_radius=6)
                pygame.draw.rect(screen, config.COLOR_PANEL_BORDER, sr, 1, border_radius=6)

            screen.blit(get_font(13).render("応援マイク（立ち上がり検知）", True, config.COLOR_TEXT_MUTED), (rect.left + 14, rect.top + 60))
            if t.voice_flash_timer > 0.0:
                vs = get_font(14, bold=True).render("ヨイショ!! 検知!", True, config.COLOR_CYAN)
                screen.blit(vs, (rect.right - vs.get_width() - 14, rect.top + 58))

            mr = pygame.Rect(rect.left + 14, rect.top + 80, rect.width - 28, 16)
            pygame.draw.rect(screen, (20, 24, 38), mr, border_radius=8)
            mic_ratio = max(0.0, min(1.0, self._normalize_mic(t, t.smooth_mic) / config.MIC_LEVEL_MAX))
            mcol = config.COLOR_RED_WARN if t.voice_fatigued else (config.COLOR_CYAN if t.voice_flash_timer > 0 else config.COLOR_GREEN)
            pygame.draw.rect(screen, mcol, (mr.left, mr.top, int(mr.width * mic_ratio), mr.height), border_radius=8)

            th_x = mr.left + int(mr.width * (self._voice_onset_threshold(tid) / config.MIC_LEVEL_MAX))
            pygame.draw.line(screen, config.COLOR_GOLD, (th_x, mr.top - 2), (th_x, mr.bottom + 2), 2)

            if not self.is_ble_game:
                hint = "[S]弱 [A]中 [D]強  |  [W]掛け声" if tid == 1 else "[K]弱 [L]中 [J]強  |  [O]掛け声"
            else:
                hint = f"Arduino: {config.TEAM_DEVICE_NAMES[tid]}  (強さ基準:{int(t.tap_calib_peak)} 声基準:{int(t.mic_calib_peak)})"
            screen.blit(get_font(12).render(hint, True, config.COLOR_TEXT_MUTED), (rect.left + 14, rect.top + 100))

        # 中央コンパクト音量パネル（対戦中でもすぐ調整＆保存可能）
        vol_rect = pygame.Rect(474, panel_y, 332, 98)
        pygame.draw.rect(screen, config.COLOR_PANEL, vol_rect, border_radius=12)
        pygame.draw.rect(screen, config.COLOR_PANEL_BORDER, vol_rect, 1, border_radius=12)

        screen.blit(get_font(12, bold=True).render("音量設定", True, config.COLOR_CYAN), (vol_rect.left + 12, vol_rect.top + 8))
        m_lbl = "ミュート" if self.sound.muted else "音声ON"
        m_bg = (88, 34, 38) if self.sound.muted else (28, 66, 52)
        m_bd = config.COLOR_RED_WARN if self.sound.muted else config.COLOR_GREEN
        self._draw_button(
            screen,
            pygame.Rect(vol_rect.right - 84, vol_rect.top + 5, 74, 22),
            m_lbl,
            self.toggle_mute,
            bg=m_bg,
            border=m_bd,
            font_size=11,
        )

        mini_rows = [
            ("beat_volume", "ピッ音", "beat_strong", config.COLOR_GOLD, vol_rect.top + 34),
            ("se_volume", "効果音", "tap_strong", config.COLOR_CYAN, vol_rect.top + 66),
        ]
        for akey, albl, tsnd, acol, ry in mini_rows:
            val = int(self.audio_settings.get(akey, 100.0))
            screen.blit(get_font(12, bold=True).render(albl, True, acol), (vol_rect.left + 12, ry + 4))
            self._draw_button(
                screen,
                pygame.Rect(vol_rect.left + 68, ry, 44, 24),
                "-10",
                lambda k=akey, ts=tsnd: self.adjust_audio_setting(k, -10.0, ts),
                font_size=12,
            )
            vs = get_font(13, bold=True).render(f"{val:3d}%", True, config.COLOR_TEXT_MAIN)
            screen.blit(vs, (vol_rect.left + 118 + (52 - vs.get_width()) // 2, ry + 4))
            self._draw_button(
                screen,
                pygame.Rect(vol_rect.left + 176, ry, 44, 24),
                "+10",
                lambda k=akey, ts=tsnd: self.adjust_audio_setting(k, 10.0, ts),
                font_size=12,
            )
            self._draw_button(
                screen,
                pygame.Rect(vol_rect.right - 98, ry, 88, 24),
                "試聴",
                lambda ts=tsnd: self.sound.play(ts),
                bg=(32, 44, 66),
                border=acol,
                font_size=11,
            )

        mid_hint = (
            "[SPACE]開始 [C]ゼロ点校正 [V]個人校正 [M]音 [ESC]ホーム"
            if self.is_ble_game
            else "[SPACE]開始 [C]個人校正 [M]音 [R]リセット [ESC]ホーム"
        )
        ms = get_font(12).render(mid_hint, True, config.COLOR_TEXT_MUTED)
        screen.blit(ms, (config.WINDOW_WIDTH // 2 - ms.get_width() // 2, config.WINDOW_HEIGHT - 26))

    def _draw_team_judge_popups(self, screen: pygame.Surface) -> None:
        base_y = 188 if (self.burst is not None and self.phase == "FIGHTING") else 140
        for tid, bx in ((1, 210), (2, config.WINDOW_WIDTH - 210)):
            t = self.teams[tid]
            if t.last_judge_timer > 0.0 and t.last_judge_text:
                y_off = int((1.05 - t.last_judge_timer) * 24)
                surf = get_font(20, bold=True).render(t.last_judge_text, True, t.last_judge_color)
                screen.blit(surf, (bx - surf.get_width() // 2, base_y - y_off))

    def _draw_banners(self, screen: pygame.Surface) -> None:
        for bn in self.banners:
            s = get_font(bn.size, bold=True).render(bn.text, True, bn.color)
            sh = get_font(bn.size, bold=True).render(bn.text, True, (12, 14, 22))
            screen.blit(sh, (bn.x - s.get_width() // 2 + 2, bn.y + 2))
            screen.blit(s, (bn.x - s.get_width() // 2, bn.y))

    def _draw_phase_overlays(self, screen: pygame.Surface) -> None:
        cx = config.WINDOW_WIDTH // 2
        if self.phase == "READY":
            card = pygame.Rect(cx - 320, 126, 640, 132)
            pygame.draw.rect(screen, (18, 22, 36), card, border_radius=16)
            pygame.draw.rect(screen, config.COLOR_GOLD, card, 2, border_radius=16)
            t1 = get_font(28, bold=True).render("息ぴったり！応援トントン相撲 3D", True, config.COLOR_GOLD)
            sub_cal = "[C]ゼロ点校正 / [V]個人差校正" if self.is_ble_game else "[C] 個人差キャリブレーション(5秒)"
            t2 = get_font(17, bold=True).render(f"[SPACE] で取り組み開始！   {sub_cal}", True, config.COLOR_TEXT_MAIN)
            t3 = get_font(14).render("リズムに合わせて叩き、相方が同じ瞬間に「ヨイショ！」で強化！", True, config.COLOR_TEXT_MUTED)
            screen.blit(t1, (card.centerx - t1.get_width() // 2, card.top + 16))
            screen.blit(t2, (card.centerx - t2.get_width() // 2, card.top + 60))
            screen.blit(t3, (card.centerx - t3.get_width() // 2, card.top + 96))

        elif self.phase == "CALIBRATING":
            rem = max(0.0, config.CALIBRATION_DURATION_SEC - self.calib_elapsed)
            card = pygame.Rect(cx - 320, 126, 640, 140)
            pygame.draw.rect(screen, (18, 28, 42), card, border_radius=16)
            pygame.draw.rect(screen, config.COLOR_CYAN, card, 2, border_radius=16)
            t1 = get_font(26, bold=True).render(f"個人差キャリブレーション中... 残り {rem:.1f}秒", True, config.COLOR_CYAN)
            t2 = get_font(16).render("両チームとも普段の強さで叩いて、「ヨイショ！」と叫んでください", True, config.COLOR_TEXT_MAIN)
            t3 = get_font(14).render("[SPACE] で今すぐ確定して完了", True, config.COLOR_TEXT_MUTED)
            screen.blit(t1, (card.centerx - t1.get_width() // 2, card.top + 18))
            screen.blit(t2, (card.centerx - t2.get_width() // 2, card.top + 64))
            screen.blit(t3, (card.centerx - t3.get_width() // 2, card.top + 100))

        elif self.phase == "COUNTDOWN":
            rem_beats = int(math.ceil(-self.song_time / config.BEAT_SEC))
            txt = str(max(1, rem_beats)) if rem_beats >= 1 else "はっけよい!"
            s = get_font(78, bold=True).render(txt, True, config.COLOR_GOLD)
            sh = get_font(78, bold=True).render(txt, True, (10, 12, 20))
            screen.blit(sh, (cx - s.get_width() // 2 + 4, 154))
            screen.blit(s, (cx - s.get_width() // 2, 150))
            if self.calibrating_banner_timer > 0 and self.is_ble_game:
                cal_surf = get_font(16, bold=True).render("※ ゼロ点校正中！ 梁から手を離して構えてください", True, config.COLOR_GREEN)
                screen.blit(cal_surf, (cx - cal_surf.get_width() // 2, 240))

        elif self.phase == "FINISHED":
            card = pygame.Rect(cx - 410, 122, 820, 310)
            overlay = pygame.Surface((card.width, card.height), pygame.SRCALPHA)
            pygame.draw.rect(overlay, (16, 20, 34, 232), overlay.get_rect(), border_radius=18)
            screen.blit(overlay, card.topleft)
            wcol = config.TEAM_COLORS[self.winner]["primary"] if self.winner in (1, 2) else config.COLOR_GOLD
            pygame.draw.rect(screen, wcol, card, 3, border_radius=18)

            head = f"勝者：{config.TEAM_COLORS[self.winner]['name']}!!" if self.winner in (1, 2) else "勝負あり：引き分け！"
            h_surf = get_font(34, bold=True).render(head, True, config.COLOR_GOLD)
            r_surf = get_font(16).render(self.win_reason, True, config.COLOR_TEXT_MAIN)
            screen.blit(h_surf, (card.centerx - h_surf.get_width() // 2, card.top + 16))
            screen.blit(r_surf, (card.centerx - r_surf.get_width() // 2, card.top + 60))

            for idx, tid in enumerate((1, 2)):
                t = self.teams[tid]
                st = config.TEAM_COLORS[tid]
                title_name, title_desc = t.compute_title(is_winner=(self.winner == tid))
                sub = pygame.Rect(card.left + 22 + idx * 394, card.top + 96, 380, 158)
                pygame.draw.rect(screen, config.COLOR_PANEL, sub, border_radius=12)
                pygame.draw.rect(screen, st["primary"], sub, 2, border_radius=12)

                screen.blit(get_font(17, bold=True).render(st["name"], True, st["light"]), (sub.left + 14, sub.top + 12))
                screen.blit(get_font(24, bold=True).render(f"称号「{title_name}」", True, config.COLOR_GOLD), (sub.left + 14, sub.top + 42))
                screen.blit(get_font(13).render(title_desc, True, config.COLOR_TEXT_MAIN), (sub.left + 14, sub.top + 82))
                stats = f"シンクロ率: {t.overall_sync_pct}%  |  最大連: {t.max_sync_streak}  |  ため: {t.charged_hits}  |  必殺: {t.burst_successes}"
                screen.blit(get_font(12).render(stats, True, config.COLOR_TEXT_MUTED), (sub.left + 14, sub.top + 118))

            foot = get_font(18, bold=True).render("[SPACE] でもう一番！   [R] 待機画面   [ESC] ホームへ", True, config.COLOR_GREEN)
            screen.blit(foot, (card.centerx - foot.get_width() // 2, card.bottom - 38))


# =========================================================
# 10. エントリーポイント
# =========================================================
def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="息ぴったり！応援トントン相撲 3D (2vs2 IoT Game)")
    parser.add_argument("--ble", action="store_true", help="ホーム画面を飛ばして直接 Arduino 2台対戦モードで起動する")
    parser.add_argument("--monitor", action="store_true", help="ホーム画面を飛ばして直接 接続確認・センサ値調整モードで起動する")
    parser.add_argument("--screenshot", type=str, default=None, help="1フレーム描画してPNG保存し終了する（描画確認用）")
    parser.add_argument("--screen", choices=("home", "monitor", "keyboard", "ble"), default="home", help="--screenshot 時に描画する画面")
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    if args.screenshot:
        initial = {"home": "HOME", "monitor": "MONITOR", "keyboard": "KEYBOARD_GAME", "ble": "BLE_GAME"}[args.screen]
    elif args.ble:
        initial = "BLE_GAME"
    elif args.monitor:
        initial = "MONITOR"
    else:
        initial = "HOME"

    pygame.init()
    screen = pygame.display.set_mode((config.WINDOW_WIDTH, config.WINDOW_HEIGHT))
    pygame.display.set_caption(config.WINDOW_TITLE)
    clock = pygame.time.Clock()

    app = TontonSumoApp(initial_screen="HOME" if args.screenshot else initial)
    if args.screenshot:
        app.screen_mode = initial

    try:
        if args.screenshot:
            if initial == "MONITOR":
                app.teams[1].ble_status = "connected"
                app.teams[1].ble_detail = "tontonsumo_1"
                app.teams[1].mic_level = 740.0
                app.teams[1].smooth_mic = 740.0
                app.teams[1].mic_raw_p2p = 1220
                app.teams[1].monitor_taps = 7
                app.teams[1].last_tap_power = 82
                app.teams[1].tap_flash_timer = 0.2
                app.teams[1].recent_vib_max = 780.0
                app.teams[1].vib_delta_peak = 310.0
                app.teams[1].vib_history = deque(
                    [20 + (620 * math.exp(-((i - 65) ** 2) / 18.0)) + (300 * math.exp(-((i - 95) ** 2) / 10.0)) for i in range(110)],
                    maxlen=110,
                )
                app.teams[2].ble_status = "scanning"
                app.teams[2].ble_detail = "'tontonsumo_2' 探索中"
            elif initial in ("KEYBOARD_GAME", "BLE_GAME"):
                app.phase = "FIGHTING"
                app.song_time = 2.0 * config.BEAT_SEC
                app.last_beat_index = 2
                app.match_elapsed = 18.4
                app.position = 24.0
                app.display_position = 24.0
                app.teams[1].charge_ready = True
                app.teams[1].burst_gauge = 2.0
                app.teams[2].burst_gauge = 1.0
                app.teams[1].recent_sync_window = [True, True, False, True, True]
                app.teams[2].recent_sync_window = [True, False, True]
                app.teams[1].mic_level = 820.0
                app.teams[1].smooth_mic = 820.0
                app._update_voice_detector(app.teams[1], 0.016)
                app.trigger_tap(1, tap_power=88)
                app.update(0.016)

            app.draw(screen)
            pygame.display.flip()
            pygame.image.save(screen, args.screenshot)
            print(f"Saved screenshot to {args.screenshot}")
            return

        running = True
        while running:
            dt = min(clock.tick(config.FPS) / 1000.0, 0.05)
            for event in pygame.event.get():
                if not app.handle_event(event):
                    running = False
                    break
            app.update(dt)
            app.draw(screen)
            pygame.display.flip()
    finally:
        app.stop_ble()
        pygame.quit()



if __name__ == "__main__":
    main()
