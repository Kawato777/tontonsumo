"""
息ぴったり！応援トントン相撲 3D (tontonsumo) プレゼンテーション生成スクリプト

実行方法:
  uv run --offline --with python-pptx --with pillow python presentation/build_pptx.py
"""

from __future__ import annotations

import os
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml import parse_xml
from pptx.oxml.ns import nsdecls, qn
from pptx.util import Inches, Pt

# =========================================================
# パス設定
# =========================================================
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOTS_DIR = os.path.join(BASE_DIR, "presentation", "shots")
OUT_PPTX = os.path.join(BASE_DIR, "tontonsumo_presentation.pptx")

# =========================================================
# デザインシステム（和モダン × IoT テック）
# =========================================================
SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)

FONT_JP = "Hiragino Sans"  # macOS PowerPoint / Keynote で鮮明に表示される日本語ゴシック

# カラーパレット
C_NAVY = RGBColor(0x14, 0x18, 0x26)        # 墨ネイビー（カバー背景・濃い見出し）
C_NAVY_MID = RGBColor(0x1F, 0x26, 0x3C)    # ダークパネル
C_BG_LIGHT = RGBColor(0xF7, 0xF5, 0xEF)    # 和紙アイボリー（本文スライド背景）
C_CARD = RGBColor(0xFF, 0xFF, 0xFF)        # カード白
C_CARD_TINT = RGBColor(0xEF, 0xEC, 0xE3)   # 薄い砂色カード
C_BORDER = RGBColor(0xDB, 0xD4, 0xC6)      # 落ち着いた枠線

C_RED = RGBColor(0xD8, 0x3A, 0x3C)         # 東・赤チーム（朱色）
C_RED_BG = RGBColor(0xFD, 0xEF, 0xEF)      # 赤の淡い背景
C_BLUE = RGBColor(0x28, 0x6C, 0xDE)        # 西・青チーム（藍色）
C_BLUE_BG = RGBColor(0xEE, 0xF4, 0xFD)     # 青の淡い背景
C_GOLD = RGBColor(0xD6, 0x94, 0x1B)        # 土俵ゴールド（明背景用）
C_GOLD_BRIGHT = RGBColor(0xF8, 0xCC, 0x48) # 土俵ゴールド（暗背景用）
C_GOLD_BG = RGBColor(0xFD, 0xF6, 0xE4)     # 金の淡い背景
C_GREEN = RGBColor(0x1E, 0x96, 0x60)       # BLE接続・成功グリーン
C_GREEN_BG = RGBColor(0xEB, 0xF8, 0xF1)    # 緑の淡い背景
C_CYAN = RGBColor(0x1C, 0x8C, 0xB8)        # マイク・防御シアン

C_TEXT = RGBColor(0x22, 0x27, 0x36)        # 本文ダーク
C_MUTED = RGBColor(0x5E, 0x67, 0x7D)       # 補足グレー
C_WHITE = RGBColor(0xFF, 0xFF, 0xFF)
C_LIGHT_TEXT = RGBColor(0xE8, 0xEC, 0xF6)
C_LIGHT_MUTED = RGBColor(0xA4, 0xB0, 0xCA)


# =========================================================
# ヘルパー関数
# =========================================================
def set_slide_bg(slide, color: RGBColor) -> None:
    bg = slide.background
    fill = bg.fill
    fill.solid()
    fill.fore_color.rgb = color


def apply_jp_font(run, size_pt: float, bold: bool = False, color: RGBColor = C_TEXT, font_name: str = FONT_JP) -> None:
    run.font.name = font_name
    run.font.size = Pt(size_pt)
    run.font.bold = bold
    run.font.color.rgb = color
    rPr = run._r.get_or_add_rPr()
    for tag in ("a:ea", "a:cs"):
        el = rPr.find(qn(tag))
        if el is None:
            el = parse_xml(f'<{tag} {nsdecls("a")} typeface="{font_name}"/>')
            rPr.append(el)
        else:
            el.set("typeface", font_name)


def add_rect(
    slide,
    left,
    top,
    width,
    height,
    fill_color: RGBColor | None = C_CARD,
    line_color: RGBColor | None = None,
    line_pt: float = 1.0,
    rounded: bool = False,
    radius: float = 0.06,
):
    shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
    shp = slide.shapes.add_shape(shape_type, left, top, width, height)
    if rounded:
        try:
            shp.adjustments[0] = radius
        except Exception:
            pass
    if fill_color is not None:
        shp.fill.solid()
        shp.fill.fore_color.rgb = fill_color
    else:
        shp.fill.background()
    if line_color is not None:
        shp.line.color.rgb = line_color
        shp.line.width = Pt(line_pt)
    else:
        shp.line.fill.background()
    shp.shadow.inherit = False
    return shp


def add_textbox(
    slide,
    left,
    top,
    width,
    height,
    text: str = "",
    size_pt: float = 13,
    bold: bool = False,
    color: RGBColor = C_TEXT,
    align=PP_ALIGN.LEFT,
    valign=MSO_ANCHOR.TOP,
    line_spacing: float = 1.2,
    margin_lr: float = 0.04,
    margin_tb: float = 0.02,
):
    tb = slide.shapes.add_textbox(left, top, width, height)
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = valign
    tf.margin_left = Inches(margin_lr)
    tf.margin_right = Inches(margin_lr)
    tf.margin_top = Inches(margin_tb)
    tf.margin_bottom = Inches(margin_tb)
    if text:
        lines = text.split("\n")
        for idx, line in enumerate(lines):
            p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
            p.alignment = align
            p.line_spacing = line_spacing
            r = p.add_run()
            r.text = line
            apply_jp_font(r, size_pt=size_pt, bold=bold, color=color)
    return tb


def add_bullets(
    slide,
    left,
    top,
    width,
    height,
    items: list[tuple[str, str]],
    size_pt: float = 12.5,
    lead_color: RGBColor = C_NAVY,
    body_color: RGBColor = C_TEXT,
    space_after_pt: float = 6,
    line_spacing: float = 1.22,
    bullet_char: str = "● ",
    bullet_color: RGBColor = C_RED,
):
    tb = slide.shapes.add_textbox(left, top, width, height)
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = Inches(0.03)
    tf.margin_right = Inches(0.03)
    tf.margin_top = Inches(0.02)
    tf.margin_bottom = Inches(0.02)
    for idx, (lead, body) in enumerate(items):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.space_after = Pt(space_after_pt)
        p.line_spacing = line_spacing
        if bullet_char:
            r0 = p.add_run()
            r0.text = bullet_char
            apply_jp_font(r0, size_pt=size_pt, bold=True, color=bullet_color)
        if lead:
            r1 = p.add_run()
            r1.text = lead
            apply_jp_font(r1, size_pt=size_pt, bold=True, color=lead_color)
        if body:
            r2 = p.add_run()
            r2.text = body
            apply_jp_font(r2, size_pt=size_pt, bold=False, color=body_color)
    return tb


def add_pill(
    slide,
    left,
    top,
    width,
    height,
    text: str,
    fill_color: RGBColor,
    text_color: RGBColor = C_WHITE,
    size_pt: float = 10.5,
    bold: bool = True,
):
    shp = add_rect(slide, left, top, width, height, fill_color=fill_color, rounded=True, radius=0.45)
    tf = shp.text_frame
    tf.word_wrap = False
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.margin_left = Inches(0.06)
    tf.margin_right = Inches(0.06)
    tf.margin_top = Inches(0.01)
    tf.margin_bottom = Inches(0.01)
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = text
    apply_jp_font(r, size_pt=size_pt, bold=bold, color=text_color)
    return shp


def add_picture_framed(
    slide,
    img_path: str,
    left,
    top,
    width,
    height,
    border_color: RGBColor = C_NAVY,
    border_pt: float = 2.0,
    caption: str | None = None,
):
    # 外枠の背景パネル
    pad = Inches(0.05)
    add_rect(
        slide,
        left - pad,
        top - pad,
        width + pad * 2,
        height + pad * 2,
        fill_color=C_NAVY,
        line_color=border_color,
        line_pt=border_pt,
        rounded=True,
        radius=0.03,
    )
    # アスペクト比 (1280x780 = 1.641) を保って内接配置
    img_ratio = 1280.0 / 780.0
    box_ratio = width / height
    if box_ratio > img_ratio:
        draw_h = height
        draw_w = int(height * img_ratio)
        draw_l = left + (width - draw_w) // 2
        draw_t = top
    else:
        draw_w = width
        draw_h = int(width / img_ratio)
        draw_l = left
        draw_t = top + (height - draw_h) // 2
    slide.shapes.add_picture(img_path, draw_l, draw_t, width=draw_w, height=draw_h)
    if caption:
        add_textbox(
            slide,
            left,
            top + height + Inches(0.08),
            width,
            Inches(0.32),
            caption,
            size_pt=9.8,
            bold=False,
            color=C_MUTED,
            align=PP_ALIGN.CENTER,
        )


def add_header(
    slide,
    section_label: str,
    section_color: RGBColor,
    title: str,
    subtitle: str,
    page_num: int,
    total_pages: int = 9,
) -> None:
    set_slide_bg(slide, C_BG_LIGHT)
    # 上部の細いアクセントバー（東・赤と西・青のツートーン）
    add_rect(slide, Inches(0), Inches(0), SLIDE_W * 0.5, Inches(0.08), fill_color=C_RED)
    add_rect(slide, SLIDE_W * 0.5, Inches(0), SLIDE_W * 0.5, Inches(0.08), fill_color=C_BLUE)

    # セクションピル
    add_pill(slide, Inches(0.55), Inches(0.28), Inches(2.15), Inches(0.30), section_label, fill_color=section_color, size_pt=10)

    # タイトル
    add_textbox(slide, Inches(0.55), Inches(0.62), Inches(11.6), Inches(0.52), title, size_pt=24, bold=True, color=C_NAVY)

    # サブタイトル（キーメッセージ）
    add_textbox(slide, Inches(0.55), Inches(1.13), Inches(12.2), Inches(0.36), subtitle, size_pt=12.5, bold=False, color=C_MUTED)

    # 薄い区切り線
    add_rect(slide, Inches(0.55), Inches(1.52), Inches(12.23), Inches(0.018), fill_color=C_BORDER)

    # フッター
    add_textbox(
        slide,
        Inches(0.55),
        Inches(7.12),
        Inches(8.0),
        Inches(0.28),
        "息ぴったり！応援トントン相撲 3D  |  オリジナルIoTデバイス考案・試作",
        size_pt=9.5,
        color=C_MUTED,
    )
    add_textbox(
        slide,
        Inches(11.5),
        Inches(7.12),
        Inches(1.28),
        Inches(0.28),
        f"{page_num} / {total_pages}",
        size_pt=10,
        bold=True,
        color=C_NAVY,
        align=PP_ALIGN.RIGHT,
    )


def add_arrow_right(slide, left, top, width, height, color: RGBColor = C_GOLD):
    shp = slide.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, left, top, width, height)
    shp.fill.solid()
    shp.fill.fore_color.rgb = color
    shp.line.fill.background()
    shp.shadow.inherit = False
    return shp


def add_arrow_lr(slide, left, top, width, height, color: RGBColor = C_GOLD):
    shp = slide.shapes.add_shape(MSO_SHAPE.LEFT_RIGHT_ARROW, left, top, width, height)
    shp.fill.solid()
    shp.fill.fore_color.rgb = color
    shp.line.fill.background()
    shp.shadow.inherit = False
    return shp


# =========================================================
# スライド構築関数
# =========================================================
def build_slide_1_cover(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_slide_bg(slide, C_NAVY)

    # 左端の和風縦アクセント帯
    add_rect(slide, Inches(0), Inches(0), Inches(0.22), SLIDE_H * 0.5, fill_color=C_RED)
    add_rect(slide, Inches(0), SLIDE_H * 0.5, Inches(0.22), SLIDE_H * 0.5, fill_color=C_BLUE)

    # 右側に薄い装飾ブロック
    add_rect(slide, Inches(6.55), Inches(0), Inches(6.783), SLIDE_H, fill_color=C_NAVY_MID)

    # 左カラム：タイトル・コピー・構成バッジ
    add_pill(
        slide,
        Inches(0.75),
        Inches(1.05),
        Inches(3.35),
        Inches(0.36),
        "ORIGINAL IoT DEVICE PROTOTYPE",
        fill_color=C_GOLD_BRIGHT,
        text_color=C_NAVY,
        size_pt=10.5,
    )

    add_textbox(
        slide,
        Inches(0.72),
        Inches(1.62),
        Inches(5.65),
        Inches(1.65),
        "息ぴったり！\n応援トントン相撲 3D",
        size_pt=38,
        bold=True,
        color=C_WHITE,
        line_spacing=1.18,
    )

    # ゴールドの短いアクセントライン
    add_rect(slide, Inches(0.78), Inches(3.48), Inches(1.6), Inches(0.06), fill_color=C_GOLD_BRIGHT)

    add_textbox(
        slide,
        Inches(0.75),
        Inches(3.72),
        Inches(5.55),
        Inches(1.05),
        "「梁の振動センサ × マイク掛け声」の2軸入力と\nArduino 2台同時BLE通信で実現する\n2対2 リズム協力型 IoT 対戦ゲームデバイス",
        size_pt=14.5,
        color=C_LIGHT_TEXT,
        line_spacing=1.35,
    )

    # 本資料の3本柱ミニカード
    pillars = [
        ("01", "コンセプト", "用途・面白さ・工夫点", C_RED),
        ("02", "設計指針", "着想・回路・BLE・3D", C_GOLD_BRIGHT),
        ("03", "作製・測定", "実測調整・デモ結果", C_BLUE),
    ]
    for i, (num, title, desc, col) in enumerate(pillars):
        px = Inches(0.75 + i * 1.88)
        py = Inches(5.20)
        add_rect(slide, px, py, Inches(1.75), Inches(1.22), fill_color=C_NAVY_MID, line_color=col, line_pt=1.5, rounded=True, radius=0.08)
        add_textbox(slide, px + Inches(0.12), py + Inches(0.10), Inches(0.6), Inches(0.32), num, size_pt=15, bold=True, color=col)
        add_textbox(slide, px + Inches(0.12), py + Inches(0.45), Inches(1.52), Inches(0.34), title, size_pt=13, bold=True, color=C_WHITE)
        add_textbox(slide, px + Inches(0.10), py + Inches(0.82), Inches(1.56), Inches(0.32), desc, size_pt=9.0, color=C_LIGHT_MUTED)

    # 右カラム：実機3Dゲーム画面の大型プレビュー
    add_picture_framed(
        slide,
        os.path.join(SHOTS_DIR, "battle_sync.png"),
        Inches(6.95),
        Inches(1.38),
        Inches(5.90),
        Inches(3.60),
        border_color=C_GOLD_BRIGHT,
        border_pt=2.5,
    )

    # 画面下の特徴バッジ（3つ）
    tags = [
        ("Nano 33 IoT ×2", "Arduino BLE 2台同時"),
        ("振動(A0)＋マイク(A1)", "叩き × 掛け声シンクロ"),
        ("Pygame 3D (60fps)", "リズム対戦＆波形調整"),
    ]
    for i, (t1, t2) in enumerate(tags):
        tx = Inches(6.95 + i * 2.00)
        ty = Inches(5.32)
        add_rect(slide, tx, ty, Inches(1.90), Inches(0.95), fill_color=C_NAVY, line_color=RGBColor(0x3D, 0x48, 0x6B), line_pt=1.2, rounded=True, radius=0.10)
        add_textbox(slide, tx + Inches(0.05), ty + Inches(0.16), Inches(1.80), Inches(0.32), t1, size_pt=9.8, bold=True, color=C_GOLD_BRIGHT, align=PP_ALIGN.CENTER)
        add_textbox(slide, tx + Inches(0.05), ty + Inches(0.52), Inches(1.80), Inches(0.32), t2, size_pt=9.5, color=C_LIGHT_TEXT, align=PP_ALIGN.CENTER)

    add_textbox(
        slide,
        Inches(0.75),
        Inches(6.88),
        Inches(11.8),
        Inches(0.35),
        "オリジナルIoTデバイスの考案・試作 発表資料   |   tontonsumo",
        size_pt=10.5,
        color=C_LIGHT_MUTED,
    )


def build_slide_2_concept_purpose(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_header(
        slide,
        "01  CONCEPT",
        C_RED,
        "コンセプト ①：何のため？／何の役に立つのか？",
        "日本の伝統遊び「トントン相撲」を2対2の協力型IoTへ進化させ、声と動きで一体感を生むパーティ・体験デバイス",
        page_num=2,
    )

    # 上段：3つの価値カード
    cards = [
        (
            "何のために作ったか",
            C_RED,
            C_RED_BG,
            [
                ("身体性×協力のIoT体験：", "画面タップやコントローラ操作ではなく、「梁を叩く」「声を出して応援する」直感動作で遊ぶデバイス。"),
                ("非対称ロール分担：", "1人では完結せず、相方と息を合わせた瞬間に最大パワーが出る設計。"),
            ],
        ),
        (
            "何の役に立つのか",
            C_BLUE,
            C_BLUE_BG,
            [
                ("アイスブレイク・交流促進：", "初対面同士でも掛け声とリズムで自然に会話・笑顔が生まれる。"),
                ("幅広い年齢層への導入性：", "ボタン暗記が不要なため、展示会・オープンキャンパス・学園祭・地域イベントで即プレイ可能。"),
            ],
        ),
        (
            "既存ゲームとの違い",
            C_GOLD,
            C_GOLD_BG,
            [
                ("無線×短時間試作の拡張性：", "モバイルバッテリー駆動のBLE無線コントローラで、机の上ならどこでも土俵になる。"),
                ("観戦者も巻き込む臨場感：", "掛け声や太鼓SE、3D力士の押し合いで周囲の観客も一体となって盛り上がれる。"),
            ],
        ),
    ]

    for i, (heading, col, tint, bullets) in enumerate(cards):
        cx = Inches(0.55 + i * 4.18)
        cy = Inches(1.72)
        cw = Inches(3.96)
        ch = Inches(2.58)
        add_rect(slide, cx, cy, cw, ch, fill_color=C_CARD, line_color=C_BORDER, line_pt=1.0, rounded=True, radius=0.05)
        add_rect(slide, cx, cy, cw, Inches(0.46), fill_color=tint, rounded=True, radius=0.05)
        add_rect(slide, cx, cy + Inches(0.30), cw, Inches(0.16), fill_color=tint)  # 下角をフラット化
        add_rect(slide, cx, cy, Inches(0.10), Inches(0.46), fill_color=col)
        add_textbox(slide, cx + Inches(0.20), cy + Inches(0.08), cw - Inches(0.30), Inches(0.34), heading, size_pt=14.5, bold=True, color=C_NAVY)
        add_bullets(slide, cx + Inches(0.16), cy + Inches(0.58), cw - Inches(0.30), ch - Inches(0.68), bullets, size_pt=11.5, bullet_color=col, space_after_pt=7)

    # 下段：2対2 役割分担ビジュアル図
    box_y = Inches(4.52)
    box_h = Inches(2.38)
    add_rect(slide, Inches(0.55), box_y, Inches(12.23), box_h, fill_color=C_CARD_TINT, line_color=C_BORDER, line_pt=1.0, rounded=True, radius=0.04)
    add_textbox(slide, Inches(0.75), box_y + Inches(0.10), Inches(6.0), Inches(0.34), "2対2 非対称チーム対戦のイメージ（各チーム2人1組）", size_pt=13.5, bold=True, color=C_NAVY)

    # 東・赤チームカード
    t1_x = Inches(0.78)
    t1_y = box_y + Inches(0.52)
    add_rect(slide, t1_x, t1_y, Inches(4.05), Inches(1.68), fill_color=C_CARD, line_color=C_RED, line_pt=2.0, rounded=True, radius=0.06)
    add_pill(slide, t1_x + Inches(0.14), t1_y + Inches(0.12), Inches(1.85), Inches(0.30), "赤チーム（東）", fill_color=C_RED, size_pt=11)
    add_textbox(slide, t1_x + Inches(2.10), t1_y + Inches(0.14), Inches(1.82), Inches(0.28), "tontonsumo_1", size_pt=10.5, bold=True, color=C_MUTED, align=PP_ALIGN.RIGHT)
    add_bullets(
        slide,
        t1_x + Inches(0.14),
        t1_y + Inches(0.52),
        Inches(3.78),
        Inches(1.08),
        [
            ("叩き手（振動センサ A0）：", "リズムに合わせて梁を叩く"),
            ("応援係（MEMSマイク A1）：", "同タイミングで「ヨイショ！」"),
        ],
        size_pt=11.5,
        bullet_color=C_RED,
        space_after_pt=5,
    )

    # 中央：3D土俵・PC融合ハブ
    add_arrow_right(slide, Inches(4.92), box_y + Inches(1.16), Inches(0.42), Inches(0.38), color=C_RED)
    mid_x = Inches(5.42)
    add_rect(slide, mid_x, t1_y, Inches(2.48), Inches(1.68), fill_color=C_NAVY, line_color=C_GOLD_BRIGHT, line_pt=2.0, rounded=True, radius=0.08)
    add_textbox(slide, mid_x + Inches(0.10), t1_y + Inches(0.18), Inches(2.28), Inches(0.36), "VS  3D土俵アリーナ", size_pt=13.5, bold=True, color=C_GOLD_BRIGHT, align=PP_ALIGN.CENTER)
    add_textbox(
        slide,
        mid_x + Inches(0.10),
        t1_y + Inches(0.58),
        Inches(2.28),
        Inches(0.95),
        "押し出し力 ＝\n基本力 × リズム × 強弱\n× 掛け声シンクロ(×1.55)",
        size_pt=11,
        bold=True,
        color=C_WHITE,
        align=PP_ALIGN.CENTER,
        line_spacing=1.28,
    )

    # 左向き矢印（青→中央）
    arr_l = slide.shapes.add_shape(MSO_SHAPE.LEFT_ARROW, Inches(7.98), box_y + Inches(1.16), Inches(0.42), Inches(0.38))
    arr_l.fill.solid()
    arr_l.fill.fore_color.rgb = C_BLUE
    arr_l.line.fill.background()
    arr_l.shadow.inherit = False

    # 西・青チームカード
    t2_x = Inches(8.48)
    add_rect(slide, t2_x, t1_y, Inches(4.05), Inches(1.68), fill_color=C_CARD, line_color=C_BLUE, line_pt=2.0, rounded=True, radius=0.06)
    add_pill(slide, t2_x + Inches(0.14), t1_y + Inches(0.12), Inches(1.85), Inches(0.30), "青チーム（西）", fill_color=C_BLUE, size_pt=11)
    add_textbox(slide, t2_x + Inches(2.10), t1_y + Inches(0.14), Inches(1.82), Inches(0.28), "tontonsumo_2", size_pt=10.5, bold=True, color=C_MUTED, align=PP_ALIGN.RIGHT)
    add_bullets(
        slide,
        t2_x + Inches(0.14),
        t1_y + Inches(0.52),
        Inches(3.78),
        Inches(1.08),
        [
            ("叩き手（振動センサ A0）：", "リズムに合わせて梁を叩く"),
            ("応援係（MEMSマイク A1）：", "同タイミングで「ヨイショ！」"),
        ],
        size_pt=11.5,
        bullet_color=C_BLUE,
        space_after_pt=5,
    )


def build_slide_3_concept_fun(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_header(
        slide,
        "01  CONCEPT",
        C_RED,
        "コンセプト ②：面白ポイント＆ゲーム性の工夫点",
        "単なる「連打ゲー・大声ゲー」を排除し、2人の『息ぴったり』と攻守の駆け引きが勝敗を分ける仕組みを設計",
        page_num=3,
    )

    # 左カラム：4つの面白ポイントカード
    points = [
        (
            "① 100 BPM リズム＆連打無効化",
            "1拍(0.6秒)に1回のみ有効。力任せの連打は「連打無効」となり、拍にビタ押し(±0.11s)すると倍率×1.30。",
            C_RED,
        ),
        (
            "② 掛け声立ち上がり検知＆叫びっぱなし対策",
            "叩く瞬間(±0.22s)の「ヨイショ！」で×1.55ボーナス。0.48秒以上叫び続けると「声枯れ警告」で無効化。",
            C_CYAN,
        ),
        (
            "③ 1拍休む駆け引き「ため攻撃」",
            "あえて1拍休むことで次の一撃が威力×1.55・必殺ゲージ獲得2倍へ強化。攻めるか貯めるかの判断が熱い。",
            C_GOLD,
        ),
        (
            "④ 必殺「どすこいバースト」＆防御「踏ん張り」",
            "息ぴったり3回で4拍リズム必殺技が発動。防御側も3拍目休み→4拍目「弱ドン＋短声」で威力65%軽減！",
            C_BLUE,
        ),
    ]

    for i, (title, desc, col) in enumerate(points):
        cy = Inches(1.70 + i * 1.32)
        add_rect(slide, Inches(0.55), cy, Inches(5.45), Inches(1.20), fill_color=C_CARD, line_color=C_BORDER, line_pt=1.0, rounded=True, radius=0.06)
        add_rect(slide, Inches(0.55), cy, Inches(0.11), Inches(1.20), fill_color=col)
        add_textbox(slide, Inches(0.76), cy + Inches(0.09), Inches(5.12), Inches(0.32), title, size_pt=13, bold=True, color=C_NAVY)
        add_textbox(slide, Inches(0.76), cy + Inches(0.43), Inches(5.12), Inches(0.72), desc, size_pt=11, color=C_TEXT, line_spacing=1.22)

    # 右カラム：実際の対戦ゲーム画面（battle_sync.png）＋ 画面解説バー
    add_picture_framed(
        slide,
        os.path.join(SHOTS_DIR, "battle_sync.png"),
        Inches(6.25),
        Inches(1.74),
        Inches(6.50),
        Inches(3.96),
        border_color=C_NAVY,
        border_pt=2.0,
    )

    # 画面下の見どころ解説チップ3つ
    notes = [
        ("3D土俵＆力士", "叩き・シンクロで\n衝撃波＆土俵が揺れる", C_GOLD),
        ("左右独立リズムバー", "「良!! 息ぴったり!」と\n早遅ズレを即可視化", C_RED),
        ("必殺ゲージ＆マイク", "立ち上がり検知と\nため状態をリアルタイム表示", C_BLUE),
    ]
    for i, (nt, nd, ncol) in enumerate(notes):
        nx = Inches(6.25 + i * 2.20)
        ny = Inches(5.86)
        add_rect(slide, nx, ny, Inches(2.10), Inches(1.06), fill_color=C_CARD, line_color=ncol, line_pt=1.5, rounded=True, radius=0.08)
        add_textbox(slide, nx + Inches(0.08), ny + Inches(0.10), Inches(1.94), Inches(0.30), nt, size_pt=11.5, bold=True, color=ncol, align=PP_ALIGN.CENTER)
        add_textbox(slide, nx + Inches(0.08), ny + Inches(0.42), Inches(1.94), Inches(0.56), nd, size_pt=10, color=C_TEXT, align=PP_ALIGN.CENTER, line_spacing=1.2)


def build_slide_4_design_ideation(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_header(
        slide,
        "02  DESIGN GUIDELINES",
        C_GOLD,
        "設計指針 ①：アイデアの着想とシステム全体アーキテクチャ",
        "短時間試作で「確実に動く・低遅延・無線2台同時」を実現するための着想プロセスとスレッド分離設計",
        page_num=4,
    )

    # 上段：アイデア着想3ステップ
    add_textbox(slide, Inches(0.55), Inches(1.62), Inches(5.0), Inches(0.30), "アイデア着想のプロセス", size_pt=13, bold=True, color=C_NAVY)
    steps = [
        ("STEP 1  課題の着眼", "従来のトントン相撲は「1人 vs 1人の単調な連打」になりがちで、協力や戦略性が薄い。", C_RED),
        ("STEP 2  2軸センサ着想", "「振動（叩く手）」と「音（応援の声）」を組み合わせ、2人1組の協力プレイへ昇華。", C_GOLD),
        ("STEP 3  試作最適化", "共通コード(TEAM_ID切替)＋BLE無線＋PC 3D描画で短時間構築と高完成度を両立。", C_BLUE),
    ]
    for i, (st_title, st_body, st_col) in enumerate(steps):
        sx = Inches(0.55 + i * 4.20)
        sy = Inches(1.96)
        sw = Inches(3.82)
        sh = Inches(1.30)
        add_rect(slide, sx, sy, sw, sh, fill_color=C_CARD, line_color=st_col, line_pt=1.5, rounded=True, radius=0.08)
        add_pill(slide, sx + Inches(0.14), sy + Inches(0.12), Inches(2.05), Inches(0.28), st_title, fill_color=st_col, size_pt=10)
        add_textbox(slide, sx + Inches(0.14), sy + Inches(0.48), sw - Inches(0.28), Inches(0.75), st_body, size_pt=11, color=C_TEXT, line_spacing=1.22)
        if i < 2:
            add_arrow_right(slide, sx + sw + Inches(0.06), sy + Inches(0.46), Inches(0.26), Inches(0.34), color=C_GOLD)

    # 下段：システム全体構成図（完全ベクター図）
    arch_y = Inches(3.48)
    arch_h = Inches(3.44)
    add_rect(slide, Inches(0.55), arch_y, Inches(12.23), arch_h, fill_color=C_CARD_TINT, line_color=C_BORDER, line_pt=1.0, rounded=True, radius=0.04)
    add_textbox(slide, Inches(0.75), arch_y + Inches(0.10), Inches(8.0), Inches(0.32), "システム全体アーキテクチャ（双方向BLE通信 ＋ スレッド分離設計）", size_pt=13, bold=True, color=C_NAVY)

    # 左：Arduino 2台ボックス
    for idx, (name, dev, col, by_off) in enumerate([
        ("赤チーム機 (Peripheral 1)", "LOCAL_NAME: tontonsumo_1", C_RED, 0.52),
        ("青チーム機 (Peripheral 2)", "LOCAL_NAME: tontonsumo_2", C_BLUE, 1.98),
    ]):
        ay = arch_y + Inches(by_off)
        add_rect(slide, Inches(0.78), ay, Inches(3.35), Inches(1.30), fill_color=C_CARD, line_color=col, line_pt=2.0, rounded=True, radius=0.06)
        add_textbox(slide, Inches(0.92), ay + Inches(0.08), Inches(3.10), Inches(0.28), name, size_pt=12, bold=True, color=col)
        add_textbox(slide, Inches(0.92), ay + Inches(0.35), Inches(3.10), Inches(0.24), dev, size_pt=9.5, bold=True, color=C_MUTED)
        add_textbox(
            slide,
            Inches(0.92),
            ay + Inches(0.60),
            Inches(3.10),
            Inches(0.62),
            "• Arduino Nano 33 IoT (3.3V)\n• A0: 梁振動センサ / A1: MEMSマイク\n• 信号処理・タップ積算・LED状態表示",
            size_pt=9.8,
            color=C_TEXT,
            line_spacing=1.18,
        )

    # 中央：BLE双方向通信ブロック
    ble_x = Inches(4.28)
    add_arrow_lr(slide, ble_x, arch_y + Inches(0.92), Inches(2.15), Inches(0.32), color=C_GREEN)
    add_arrow_lr(slide, ble_x, arch_y + Inches(2.54), Inches(2.15), Inches(0.32), color=C_GREEN)

    add_rect(slide, Inches(4.28), arch_y + Inches(1.36), Inches(2.15), Inches(1.06), fill_color=C_NAVY, line_color=C_GREEN, line_pt=1.5, rounded=True, radius=0.08)
    add_textbox(
        slide,
        Inches(4.32),
        arch_y + Inches(1.42),
        Inches(2.07),
        Inches(0.96),
        "BLE 双方向通信\nNotify: 35ms (即時15ms)\n5項目CSV / 累積tap\nWrite: CAL / THR / MIC",
        size_pt=8.8,
        bold=True,
        color=C_WHITE,
        align=PP_ALIGN.CENTER,
        line_spacing=1.22,
    )

    # 右：PCアプリ（スレッド分離）
    pc_x = Inches(6.58)
    pc_y = arch_y + Inches(0.50)
    pc_w = Inches(5.96)
    pc_h = Inches(2.78)
    add_rect(slide, pc_x, pc_y, pc_w, pc_h, fill_color=C_CARD, line_color=C_NAVY, line_pt=2.0, rounded=True, radius=0.05)
    add_rect(slide, pc_x, pc_y, pc_w, Inches(0.38), fill_color=C_NAVY, rounded=True, radius=0.05)
    add_rect(slide, pc_x, pc_y + Inches(0.24), pc_w, Inches(0.14), fill_color=C_NAVY)
    add_textbox(slide, pc_x + Inches(0.14), pc_y + Inches(0.05), pc_w - Inches(0.28), Inches(0.28), "PC 側 Python アプリケーション (macOS / Windows 対応)", size_pt=11.5, bold=True, color=C_GOLD_BRIGHT)

    # BGスレッド
    bg_x = pc_x + Inches(0.16)
    bg_y = pc_y + Inches(0.52)
    add_rect(slide, bg_x, bg_y, Inches(2.50), Inches(2.10), fill_color=C_GREEN_BG, line_color=C_GREEN, line_pt=1.5, rounded=True, radius=0.06)
    add_textbox(slide, bg_x + Inches(0.10), bg_y + Inches(0.08), Inches(2.30), Inches(0.30), "BG スレッド (ble_receiver)", size_pt=11, bold=True, color=C_GREEN)
    add_textbox(
        slide,
        bg_x + Inches(0.10),
        bg_y + Inches(0.40),
        Inches(2.30),
        Inches(1.60),
        "• asyncio + bleak\n• 2台並列接続 (gather)\n• local_name自動探索\n  (macOS UUID差異吸収)\n• 自動再接続＆設定送信\n• 累積tap_count差分処理\n  (パケット欠損耐性)",
        size_pt=9.6,
        color=C_TEXT,
        line_spacing=1.22,
    )

    # Queue 矢印
    add_arrow_right(slide, bg_x + Inches(2.56), bg_y + Inches(0.84), Inches(0.46), Inches(0.34), color=C_NAVY)
    add_textbox(slide, bg_x + Inches(2.44), bg_y + Inches(1.20), Inches(0.70), Inches(0.26), "Queue", size_pt=9, bold=True, color=C_NAVY, align=PP_ALIGN.CENTER)

    # メインスレッド
    mn_x = bg_x + Inches(3.10)
    add_rect(slide, mn_x, bg_y, Inches(2.54), Inches(2.10), fill_color=C_GOLD_BG, line_color=C_GOLD, line_pt=1.5, rounded=True, radius=0.06)
    add_textbox(slide, mn_x + Inches(0.10), bg_y + Inches(0.08), Inches(2.34), Inches(0.30), "メインスレッド (game.py)", size_pt=11, bold=True, color=C_GOLD)
    add_textbox(
        slide,
        mn_x + Inches(0.10),
        bg_y + Inches(0.40),
        Inches(2.34),
        Inches(1.60),
        "• Pygame 60fps GUI描画\n  (macOSメインスレッド制約対応)\n• 軽量3Dレンダリングエンジン\n• 100 BPM リズム＆掛け声判定\n• リアルタイム波形＆設定UI\n• settings.json へ即時保存\n• 和太鼓/拍子木 音声合成",
        size_pt=9.6,
        color=C_TEXT,
        line_spacing=1.22,
    )


def build_slide_5_design_hardware(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_header(
        slide,
        "02  DESIGN GUIDELINES",
        C_GOLD,
        "設計指針 ②：ハードウェア構成とエッジ側信号処理の工夫",
        "3.3V安全設計とArduino上の5段階フィルタ処理により、圧電フィルム特有のドリフト・チャタリング・ノイズを徹底対策",
        page_num=5,
    )

    # 左カラム：ハードウェア仕様＆ピン割り当て表
    lx = Inches(0.55)
    add_rect(slide, lx, Inches(1.70), Inches(5.35), Inches(5.22), fill_color=C_CARD, line_color=C_BORDER, line_pt=1.0, rounded=True, radius=0.04)
    add_textbox(slide, lx + Inches(0.18), Inches(1.82), Inches(5.0), Inches(0.34), "ハードウェア構成（各チーム1セット × 2台）", size_pt=13.5, bold=True, color=C_NAVY)

    # 3.3V安全警告バナー
    add_rect(slide, lx + Inches(0.18), Inches(2.22), Inches(4.99), Inches(0.46), fill_color=C_RED_BG, line_color=C_RED, line_pt=1.2, rounded=True, radius=0.08)
    add_textbox(
        slide,
        lx + Inches(0.24),
        Inches(2.29),
        Inches(4.86),
        Inches(0.34),
        "【重要】3.3Vロジック厳守（Nano 33 IoT：5V入力禁止）",
        size_pt=10.8,
        bold=True,
        color=C_RED,
    )

    # ピン割り当てテーブル
    rows_data = [
        ("部品", "ピン", "仕様・役割"),
        ("梁の振動センサ\n(圧電フィルム等)", "A0\n(3.3V/GND)", "12bit ADC (0〜4095)\nアナログ強弱＋振動検知"),
        ("アンプ内蔵\nMEMSマイク基板", "A1\n(3.3V/GND)", "無音時約1.65V(≈2048)\nPeak-to-Peakで音量計測"),
        ("状態確認LED\n(内蔵LED)", "LED_BUILTIN", "待機:0.5s点滅 / 接続:点灯\n叩き検知時:60ms瞬灯"),
        ("電源 (無線運用)", "USB給電", "モバイルバッテリー対応\n(while(!Serial)不使用)"),
    ]
    tbl_shape = slide.shapes.add_table(len(rows_data), 3, lx + Inches(0.18), Inches(2.82), Inches(4.99), Inches(3.10))
    tbl = tbl_shape.table
    tbl.columns[0].width = Inches(1.52)
    tbl.columns[1].width = Inches(1.28)
    tbl.columns[2].width = Inches(2.19)
    tbl.rows[0].height = Inches(0.38)
    for ri in range(1, len(rows_data)):
        tbl.rows[ri].height = Inches(0.68)

    for r_idx, row in enumerate(rows_data):
        for c_idx, val in enumerate(row):
            cell = tbl.cell(r_idx, c_idx)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            if r_idx == 0:
                cell.fill.fore_color.rgb = C_NAVY
            else:
                cell.fill.fore_color.rgb = C_CARD if r_idx % 2 == 1 else C_CARD_TINT
            p = cell.text_frame.paragraphs[0]
            p.alignment = PP_ALIGN.CENTER if c_idx == 1 or r_idx == 0 else PP_ALIGN.LEFT
            p.line_spacing = 1.15
            run = p.add_run()
            run.text = val
            apply_jp_font(
                run,
                size_pt=9.8 if r_idx > 0 else 10.5,
                bold=(r_idx == 0 or c_idx == 1),
                color=C_WHITE if r_idx == 0 else C_TEXT,
            )

    # 下部メモ：共通コード設計
    add_rect(slide, lx + Inches(0.18), Inches(6.08), Inches(4.99), Inches(0.68), fill_color=C_GOLD_BG, line_color=C_GOLD, line_pt=1.0, rounded=True, radius=0.08)
    add_textbox(
        slide,
        lx + Inches(0.28),
        Inches(6.14),
        Inches(4.80),
        Inches(0.56),
        "2台共通ファームウェア設計：先頭の #define TEAM_ID 1 / 2 を切り替えるだけで赤・青2台へ書き込み可能。",
        size_pt=10.5,
        bold=False,
        color=C_NAVY,
        line_spacing=1.2,
    )

    # 右カラム：Arduino上の5段階信号処理パイプライン
    rx = Inches(6.12)
    rw = Inches(6.66)
    add_rect(slide, rx, Inches(1.70), rw, Inches(5.22), fill_color=C_CARD, line_color=C_BORDER, line_pt=1.0, rounded=True, radius=0.04)
    add_textbox(slide, rx + Inches(0.20), Inches(1.82), rw - Inches(0.40), Inches(0.34), "エッジ側（Arduino）信号処理パイプラインの工夫", size_pt=13.5, bold=True, color=C_NAVY)

    stages = [
        ("1. ADC回り込み防止", "ハイインピーダンス圧電(A0)に対し、マイク(A1)計測直後の残留電荷を避ける「捨て読み＋20µs待機」を実装。", C_RED),
        ("2. スパイク誤爆除去", "3点中央値フィルタ(median3) ＋ しきい値2回連続超過の二重条件で、単発の静電ノイズを完全カット。", C_GOLD),
        ("3. 適応ベースライン追従", "時定数 τ=75ms のハイパス追従で押さえ方変化や焦電ドリフトを吸収。900ms張り付き時は自動ゼロ点再校正。", C_GREEN),
        ("4. 強弱計測＆二重検知防止", "22ms窓でピーク計測し pow(ratio, 0.75) で強弱正規化（破損防止）。55%減衰ヒステリシス＋110ms CDで余韻連打を遮断。", C_BLUE),
        ("5. マイク音量エンベロープ", "35ms窓のPeak-to-Peakからノイズフロアを除去し、高速アタック(0.65)・緩やかリリース(0.15)で掛け声を抽出。", C_CYAN),
    ]
    for i, (st_h, st_d, st_c) in enumerate(stages):
        sy = Inches(2.26 + i * 0.90)
        add_rect(slide, rx + Inches(0.18), sy, rw - Inches(0.36), Inches(0.80), fill_color=C_BG_LIGHT, line_color=C_BORDER, line_pt=0.8, rounded=True, radius=0.08)
        add_rect(slide, rx + Inches(0.18), sy, Inches(0.10), Inches(0.80), fill_color=st_c)
        add_textbox(slide, rx + Inches(0.36), sy + Inches(0.05), rw - Inches(0.60), Inches(0.26), st_h, size_pt=11.5, bold=True, color=st_c)
        add_textbox(slide, rx + Inches(0.36), sy + Inches(0.32), rw - Inches(0.60), Inches(0.46), st_d, size_pt=10.2, color=C_TEXT, line_spacing=1.18)


def build_slide_6_design_software(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_header(
        slide,
        "02  DESIGN GUIDELINES",
        C_GOLD,
        "設計指針 ③：ソフトウェア＆UI／UX設計（3モード統合・軽量3D）",
        "実機なしでも即検証できる開発効率と、外部アセット不要で誰でも気持ちよく遊べる体験品質を両立",
        page_num=6,
    )

    # 左：ホーム画面スクリーンショット (home.png)
    add_picture_framed(
        slide,
        os.path.join(SHOTS_DIR, "home.png"),
        Inches(0.58),
        Inches(1.76),
        Inches(6.35),
        Inches(3.87),
        border_color=C_NAVY,
        border_pt=2.0,
        caption="統合アプリ（game.py）ホーム画面：3D背景デモ・3モード選択・しきい値サマリ",
    )

    # 左下：検証フェーズの段階的アプローチ
    add_rect(slide, Inches(0.58), Inches(6.08), Inches(6.35), Inches(0.84), fill_color=C_GOLD_BG, line_color=C_GOLD, line_pt=1.2, rounded=True, radius=0.08)
    add_textbox(
        slide,
        Inches(0.74),
        Inches(6.14),
        Inches(6.05),
        Inches(0.72),
        "開発効率の工夫：キーボードモックモードを先行実装したことで、ハード組立・ハンダ付けと並行してゲームバランスや3D演出を独立検証できた。",
        size_pt=10.8,
        color=C_NAVY,
        line_spacing=1.25,
    )

    # 右：ソフトウェア設計の4本柱
    pillars = [
        (
            "3モード統合ランチャー",
            "①キーボード3D対戦（デバッグ用） ②Arduino 2台BLE本番対戦 ③センサ波形＆しきい値・音量調整を1画面からワンクリック切替。",
            C_RED,
        ),
        (
            "Pure Python 軽量3Dエンジン (Renderer3D)",
            "外部3DモデルやOpenGL依存なし。透視投影・フラットシェーディング・ZソートをPygame上に自作し、1280×780 / 60fpsで軽快動作。",
            C_BLUE,
        ),
        (
            "コード生成シンセサイザー (SoundBank)",
            "外部WAVファイル不要。拍子木・和太鼓・チャイムをサイン波合成し、リズム音（ピッ）と効果音を独立して音量調整・試聴可能。",
            C_GREEN,
        ),
        (
            "5秒間の個人差キャリブレーション ([V])",
            "プレイヤーごとの叩く強さ・声の大きさを試合前に5秒計測して正規化。力の弱い人や声の小さい人でもフェアに戦える。",
            C_GOLD,
        ),
    ]

    for i, (pt, pd, pc) in enumerate(pillars):
        py = Inches(1.72 + i * 1.32)
        add_rect(slide, Inches(7.16), py, Inches(5.62), Inches(1.20), fill_color=C_CARD, line_color=C_BORDER, line_pt=1.0, rounded=True, radius=0.06)
        add_rect(slide, Inches(7.16), py, Inches(0.11), Inches(1.20), fill_color=pc)
        add_textbox(slide, Inches(7.38), py + Inches(0.09), Inches(5.28), Inches(0.30), pt, size_pt=12.8, bold=True, color=C_NAVY)
        add_textbox(slide, Inches(7.38), py + Inches(0.42), Inches(5.28), Inches(0.72), pd, size_pt=10.8, color=C_TEXT, line_spacing=1.22)


def build_slide_7_results_hardware(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_header(
        slide,
        "03  RESULTS & DEMO",
        C_BLUE,
        "作製・測定結果 ①：実機試作とセンサ波形測定・個体差チューニング",
        "2台の試作デバイスをBLE同時接続し、リアルタイム波形モニタでセンサ個体差を可視化・無線調整して安定検知を達成",
        page_num=7,
    )

    # 左：センサ確認＆しきい値調整画面 (monitor.png)
    add_picture_framed(
        slide,
        os.path.join(SHOTS_DIR, "monitor.png"),
        Inches(0.58),
        Inches(1.76),
        Inches(7.45),
        Inches(4.54),
        border_color=C_GREEN,
        border_pt=2.0,
        caption="実機モニタ＆調整画面：赤・青2台の振動波形・しきい値ライン・マイクP2Pを同時監視",
    )

    # 左下補足
    add_textbox(
        slide,
        Inches(0.58),
        Inches(6.66),
        Inches(7.45),
        Inches(0.34),
        "※ スケッチ再書込なしに PC→Arduino へ THR / MIC / CAL コマンド送信＆ settings.json へ自動保存",
        size_pt=10.2,
        bold=True,
        color=C_GREEN,
        align=PP_ALIGN.CENTER,
    )

    # 右カラム：実測・調整結果データ（settings.jsonの実値に基づく）
    rx = Inches(8.26)
    rw = Inches(4.52)

    # カード1：実測チューニング結果表
    add_rect(slide, rx, Inches(1.72), rw, Inches(2.68), fill_color=C_CARD, line_color=C_BORDER, line_pt=1.0, rounded=True, radius=0.05)
    add_textbox(slide, rx + Inches(0.16), Inches(1.82), rw - Inches(0.32), Inches(0.32), "実測チューニング値（settings.json）", size_pt=12.8, bold=True, color=C_NAVY)

    t_rows = [
        ("パラメータ", "赤 (1号機)", "青 (2号機)"),
        ("振動 最小しきい値", "700", "160"),
        ("振動 強さMAX上限", "900", "600"),
        ("連打クールダウン", "110 ms", "110 ms"),
        ("マイク 応援/全力", "300 / 680", "300 / 680"),
        ("マイク P2P基準", "60〜1600", "60〜1600"),
    ]
    tbl_s = slide.shapes.add_table(len(t_rows), 3, rx + Inches(0.14), Inches(2.20), rw - Inches(0.28), Inches(2.06))
    tbl = tbl_s.table
    tbl.columns[0].width = Inches(1.94)
    tbl.columns[1].width = Inches(1.15)
    tbl.columns[2].width = Inches(1.15)
    for r_i, row in enumerate(t_rows):
        for c_i, val in enumerate(row):
            cell = tbl.cell(r_i, c_i)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            if r_i == 0:
                cell.fill.fore_color.rgb = C_NAVY if c_i == 0 else (C_RED if c_i == 1 else C_BLUE)
            else:
                cell.fill.fore_color.rgb = C_CARD if r_i % 2 == 1 else C_CARD_TINT
            p = cell.text_frame.paragraphs[0]
            p.alignment = PP_ALIGN.LEFT if c_i == 0 else PP_ALIGN.CENTER
            run = p.add_run()
            run.text = val
            apply_jp_font(
                run,
                size_pt=10.0,
                bold=(r_i == 0 or (r_i in (1, 2) and c_i > 0)),
                color=C_WHITE if r_i == 0 else (C_RED if (r_i in (1, 2) and c_i == 1) else (C_BLUE if (r_i in (1, 2) and c_i == 2) else C_TEXT)),
            )

    # カード2：測定から得られた知見と対策効果
    add_rect(slide, rx, Inches(4.54), rw, Inches(2.38), fill_color=C_CARD, line_color=C_BLUE, line_pt=1.5, rounded=True, radius=0.05)
    add_textbox(slide, rx + Inches(0.16), Inches(4.64), rw - Inches(0.32), Inches(0.30), "測定で判明した課題と解決結果", size_pt=12.8, bold=True, color=C_BLUE)
    add_bullets(
        slide,
        rx + Inches(0.14),
        Inches(4.98),
        rw - Inches(0.28),
        Inches(1.86),
        [
            ("梁の個体差を吸収：", "1号機(高感度:700)と2号機(160)の約4倍の感度差を、チーム別しきい値で完全均等化。"),
            ("誤検知・二重検知ゼロ：", "ヒステリシス(55%)＋110ms CDにより余韻による連打誤爆を解消。"),
            ("低遅延BLE応答：", "定期35ms＋叩き時最短15ms即時送信で、600ms拍のリズム判定に遅延感なし。"),
        ],
        size_pt=10.5,
        bullet_color=C_BLUE,
        space_after_pt=5,
    )


def build_slide_8_results_demo(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_header(
        slide,
        "03  RESULTS & DEMO",
        C_BLUE,
        "作製・測定結果 ②：ゲーム画面＆デモンストレーション結果",
        "2台同時BLE接続下での対戦デモを実施。大一番の逆転劇・必殺技と防御の攻防・称号リザルトまで安定動作を確認",
        page_num=8,
    )

    # 左：必殺技「どすこいバースト」＆防御「踏ん張り」画面
    add_picture_framed(
        slide,
        os.path.join(SHOTS_DIR, "battle_burst.png"),
        Inches(0.58),
        Inches(1.74),
        Inches(5.96),
        Inches(3.63),
        border_color=C_RED,
        border_pt=2.0,
    )
    add_rect(slide, Inches(0.58), Inches(5.48), Inches(5.96), Inches(0.92), fill_color=C_CARD, line_color=C_BORDER, line_pt=1.0, rounded=True, radius=0.06)
    add_textbox(slide, Inches(0.72), Inches(5.54), Inches(5.68), Inches(0.28), "デモ画面①：大一番（残り10秒）＆ どすこいバースト", size_pt=12, bold=True, color=C_RED)
    add_textbox(
        slide,
        Inches(0.72),
        Inches(5.84),
        Inches(5.68),
        Inches(0.52),
        "攻撃側「ドン・ドン・休み・ドーン(+声)」と防御側「休み→弱ドン+短声(65%軽減)」を画面上部バナーと左右リズムバーで直感ガイド。",
        size_pt=10.3,
        color=C_TEXT,
        line_spacing=1.2,
    )

    # 右：勝敗＆称号リザルト画面
    add_picture_framed(
        slide,
        os.path.join(SHOTS_DIR, "result.png"),
        Inches(6.80),
        Inches(1.74),
        Inches(5.96),
        Inches(3.63),
        border_color=C_GOLD,
        border_pt=2.0,
    )
    add_rect(slide, Inches(6.80), Inches(5.48), Inches(5.96), Inches(0.92), fill_color=C_CARD, line_color=C_BORDER, line_pt=1.0, rounded=True, radius=0.06)
    add_textbox(slide, Inches(6.94), Inches(5.54), Inches(5.68), Inches(0.28), "デモ画面②：土俵外押し出し決着 ＆ チーム称号リザルト", size_pt=12, bold=True, color=C_GOLD)
    add_textbox(
        slide,
        Inches(6.94),
        Inches(5.84),
        Inches(5.68),
        Inches(0.52),
        "シンクロ率・最大連続・ため・必殺数から「阿吽の呼吸」「鉄壁の踏ん張り」「空回り応援団」等の称号を自動判定し、再戦意欲を喚起。",
        size_pt=10.3,
        color=C_TEXT,
        line_spacing=1.2,
    )

    # 下部：デモ検証サマリ（4つのKPIピル）
    kpis = [
        ("BLE 2台同時接続", "安定動作・自動再接続対応", C_GREEN),
        ("60 FPS 軽量3D描画", "力士動作・衝撃波・カメラ揺れ", C_BLUE),
        ("100 BPM / 45秒試合", "掛け声同期で初見でも白熱", C_RED),
        ("手元リアルタイム調整", "個人差校正＆音量バランス変更", C_GOLD),
    ]
    for i, (k_top, k_sub, k_col) in enumerate(kpis):
        kx = Inches(0.58 + i * 3.10)
        ky = Inches(6.50)
        add_rect(slide, kx, ky, Inches(2.94), Inches(0.54), fill_color=C_NAVY, line_color=k_col, line_pt=1.5, rounded=True, radius=0.14)
        add_textbox(slide, kx + Inches(0.10), ky + Inches(0.04), Inches(2.74), Inches(0.24), k_top, size_pt=10.8, bold=True, color=C_GOLD_BRIGHT if k_col == C_GOLD else C_WHITE, align=PP_ALIGN.CENTER)
        add_textbox(slide, kx + Inches(0.10), ky + Inches(0.28), Inches(2.74), Inches(0.22), k_sub, size_pt=9.2, color=C_LIGHT_MUTED, align=PP_ALIGN.CENTER)


def build_slide_9_summary(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_header(
        slide,
        "04  SUMMARY",
        C_NAVY,
        "まとめと今後の展望",
        "「叩く×叫ぶ」の直感インタラクションと堅牢なエッジ処理・BLE双方向設計により、盛り上がる2対2 IoT対戦ゲームを完成",
        page_num=9,
    )

    # 左：本試作の成果（3項目）
    add_rect(slide, Inches(0.55), Inches(1.74), Inches(6.05), Inches(4.12), fill_color=C_CARD, line_color=C_BORDER, line_pt=1.0, rounded=True, radius=0.05)
    add_rect(slide, Inches(0.55), Inches(1.74), Inches(6.05), Inches(0.46), fill_color=C_NAVY, rounded=True, radius=0.05)
    add_rect(slide, Inches(0.55), Inches(2.04), Inches(6.05), Inches(0.16), fill_color=C_NAVY)
    add_textbox(slide, Inches(0.75), Inches(1.81), Inches(5.6), Inches(0.32), "本試作で達成したこと", size_pt=14, bold=True, color=C_GOLD_BRIGHT)

    achievements = [
        ("① コンセプトの具現化：", "2人1組の「叩き手＋応援係」が息を合わせて戦うオリジナル2対2 IoT対戦ゲームを実現。"),
        ("② 実践的な設計と信号処理：", "3.3V安全配線・適応ベースライン・ヒステリシス再武装・双方向BLE（Notify＋設定Write）で、実機個体差やノイズに強いシステムを構築。"),
        ("③ 高い完成度のデモ稼働：", "軽量3D描画・和太鼓シンセ・リアルタイム波形調整・必殺＆防御・称号まで一気通貫で安定動作を確認。"),
    ]
    add_bullets(
        slide,
        Inches(0.75),
        Inches(2.42),
        Inches(5.65),
        Inches(3.30),
        achievements,
        size_pt=12.8,
        lead_color=C_RED,
        bullet_char="",
        space_after_pt=16,
        line_spacing=1.32,
    )

    # 右：今後の展望（3項目）
    add_rect(slide, Inches(6.82), Inches(1.74), Inches(5.96), Inches(4.12), fill_color=C_CARD, line_color=C_BORDER, line_pt=1.0, rounded=True, radius=0.05)
    add_rect(slide, Inches(6.82), Inches(1.74), Inches(5.96), Inches(0.46), fill_color=C_BLUE, rounded=True, radius=0.05)
    add_rect(slide, Inches(6.82), Inches(2.04), Inches(5.96), Inches(0.16), fill_color=C_BLUE)
    add_textbox(slide, Inches(7.02), Inches(1.81), Inches(5.5), Inches(0.32), "今後の発展アイデア（Next Steps）", size_pt=14, bold=True, color=C_WHITE)

    next_steps = [
        ("① 和風筐体＆触覚フィードバック：", "3Dプリント製ミニ土俵・太鼓筐体へ収め、LEDテープや振動モータでヒット感を手元に還元。"),
        ("② 曲・BPMバリエーション拡張：", "初心者向け85 BPM〜上級者向け120 BPMの難易度選択や、お祭りBGM連動モードを追加。"),
        ("③ 大会モード・Web観戦連携：", "トーナメント表管理や勝率・シンクロ率ランキング表示により、展示会・イベント運営をさらに強化。"),
    ]
    add_bullets(
        slide,
        Inches(7.02),
        Inches(2.42),
        Inches(5.56),
        Inches(3.30),
        next_steps,
        size_pt=12.8,
        lead_color=C_BLUE,
        bullet_char="",
        space_after_pt=16,
        line_spacing=1.32,
    )

    # 下部クロージングバナー
    add_rect(slide, Inches(0.55), Inches(6.08), Inches(12.23), Inches(0.86), fill_color=C_NAVY, line_color=C_GOLD_BRIGHT, line_pt=2.0, rounded=True, radius=0.10)
    add_textbox(
        slide,
        Inches(0.80),
        Inches(6.20),
        Inches(11.73),
        Inches(0.36),
        "ご清聴ありがとうございました！",
        size_pt=18,
        bold=True,
        color=C_GOLD_BRIGHT,
        align=PP_ALIGN.CENTER,
    )
    add_textbox(
        slide,
        Inches(0.80),
        Inches(6.58),
        Inches(11.73),
        Inches(0.28),
        "息ぴったり！応援トントン相撲 3D  —  2対2 リズム協力 IoT 対戦デバイス",
        size_pt=11,
        color=C_LIGHT_TEXT,
        align=PP_ALIGN.CENTER,
    )


def main() -> None:
    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H

    build_slide_1_cover(prs)
    build_slide_2_concept_purpose(prs)
    build_slide_3_concept_fun(prs)
    build_slide_4_design_ideation(prs)
    build_slide_5_design_hardware(prs)
    build_slide_6_design_software(prs)
    build_slide_7_results_hardware(prs)
    build_slide_8_results_demo(prs)
    build_slide_9_summary(prs)

    prs.save(OUT_PPTX)
    print(f"Successfully generated: {OUT_PPTX} ({len(prs.slides)} slides)")


if __name__ == "__main__":
    main()
