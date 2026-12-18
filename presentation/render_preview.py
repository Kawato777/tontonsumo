"""
tontonsumo_presentation.pptx の全スライドを PNG レンダリング＆レイアウト自動検査するスクリプト
(Hiragino Sans 実フォントメトリクス使用)
"""
from __future__ import annotations

import io
import os
from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE, MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PPTX_PATH = os.path.join(BASE_DIR, "tontonsumo_presentation.pptx")
OUT_DIR = os.path.join(BASE_DIR, "presentation", "preview")
os.makedirs(OUT_DIR, exist_ok=True)

W_PX = 1600
H_PX = 900

FONT_REG = "/System/Library/Fonts/ヒラギノ角ゴシック W4.ttc"
FONT_BOLD = "/System/Library/Fonts/ヒラギノ角ゴシック W7.ttc"
if not os.path.exists(FONT_BOLD):
    FONT_BOLD = "/System/Library/Fonts/ヒラギノ角ゴシック W8.ttc"
if not os.path.exists(FONT_REG):
    FONT_REG = "/System/Library/Fonts/Hiragino Sans GB.ttc"

_FONT_CACHE = {}


def get_pil_font(pt: float, bold: bool) -> ImageFont.FreeTypeFont:
    # 1600px / 13.333in = 120 DPI -> 1pt = 120/72 = 1.6667 px
    px = max(8, int(round(pt * (W_PX / (13.333 * 72.0)))))
    key = (px, bold)
    if key not in _FONT_CACHE:
        path = FONT_BOLD if bold else FONT_REG
        _FONT_CACHE[key] = ImageFont.truetype(path, px)
    return _FONT_CACHE[key]


def rgb_from_fill(fill):
    try:
        if fill.type == 1:  # SOLID
            c = fill.fore_color.rgb
            if c is not None:
                return (c[0], c[1], c[2])
    except Exception:
        pass
    return None


def rgb_from_line(line):
    try:
        if line.fill.type == 1:
            c = line.color.rgb
            if c is not None:
                w = line.width.pt if line.width else 1.0
                return (c[0], c[1], c[2]), max(1, int(round(w * 1.67)))
    except Exception:
        pass
    return None, 0


def wrap_runs(draw: ImageDraw.ImageDraw, runs, max_w: float):
    """日本語・英語混在テキストをピクセル幅で折り返し、行リスト[(text, font, color)]を返す"""
    lines = []
    cur_line = []
    cur_w = 0.0

    for text, font, color in runs:
        for ch in text:
            if ch == "\n":
                lines.append(cur_line)
                cur_line = []
                cur_w = 0.0
                continue
            ch_w = draw.textlength(ch, font=font)
            if cur_w + ch_w > max_w and cur_line:
                lines.append(cur_line)
                cur_line = []
                cur_w = 0.0
            cur_line.append((ch, font, color))
            cur_w += ch_w
    if cur_line or not lines:
        lines.append(cur_line)
    return lines


def draw_text_frame(
    draw: ImageDraw.ImageDraw,
    tf,
    box_x: float,
    box_y: float,
    box_w: float,
    box_h: float,
    emu_to_px: float,
    slide_idx: int,
    warnings: list[str],
    ctx_name: str,
):
    ml = (tf.margin_left or 0) * emu_to_px
    mr = (tf.margin_right or 0) * emu_to_px
    mt = (tf.margin_top or 0) * emu_to_px
    mb = (tf.margin_bottom or 0) * emu_to_px

    inner_x = box_x + ml
    inner_y = box_y + mt
    inner_w = max(10.0, box_w - ml - mr)
    inner_h = max(10.0, box_h - mt - mb)

    rendered_lines = []  # list of (align, line_h, space_after_px, items)
    total_h = 0.0

    for p in tf.paragraphs:
        align = p.alignment or PP_ALIGN.LEFT
        ls = p.line_spacing if isinstance(p.line_spacing, float) else 1.2
        sp_after = (p.space_after.pt * (W_PX / (13.333 * 72.0))) if p.space_after else 0.0

        runs = []
        max_pt = 12.0
        for r in p.runs:
            pt = r.font.size.pt if r.font.size else 12.0
            max_pt = max(max_pt, pt)
            bold = bool(r.font.bold)
            col = (34, 39, 54)
            try:
                if r.font.color and r.font.color.rgb:
                    c = r.font.color.rgb
                    col = (c[0], c[1], c[2])
            except Exception:
                pass
            runs.append((r.text, get_pil_font(pt, bold), col))

        if not runs:
            continue

        line_h = max_pt * (W_PX / (13.333 * 72.0)) * ls
        wrapped = wrap_runs(draw, runs, inner_w if tf.word_wrap is not False else 1e9)
        for li, line_items in enumerate(wrapped):
            sa = sp_after if li == len(wrapped) - 1 else 0.0
            rendered_lines.append((align, line_h, sa, line_items))
            total_h += line_h + sa

    if total_h > inner_h + 6:
        sample = tf.text.replace("\n", " ")[:36]
        warnings.append(
            f"[Slide {slide_idx}] OVERFLOW ({ctx_name}): text_h={total_h:.0f}px > box_h={inner_h:.0f}px | '{sample}'"
        )

    # Vertical alignment
    cur_y = inner_y
    if tf.vertical_anchor == MSO_ANCHOR.MIDDLE:
        cur_y = inner_y + max(0.0, (inner_h - total_h) * 0.5)
    elif tf.vertical_anchor == MSO_ANCHOR.BOTTOM:
        cur_y = inner_y + max(0.0, inner_h - total_h)

    for align, line_h, sa, line_items in rendered_lines:
        lw = sum(draw.textlength(ch, font=f) for ch, f, _ in line_items)
        if align == PP_ALIGN.CENTER:
            cx = inner_x + (inner_w - lw) * 0.5
        elif align == PP_ALIGN.RIGHT:
            cx = inner_x + inner_w - lw
        else:
            cx = inner_x

        for ch, f, col in line_items:
            draw.text((cx, cur_y), ch, font=f, fill=col)
            cx += draw.textlength(ch, font=f)
        cur_y += line_h + sa


def render_all():
    prs = Presentation(PPTX_PATH)
    emu_to_px = W_PX / float(prs.slide_width)
    warnings = []

    for s_idx, slide in enumerate(prs.slides, start=1):
        bg_rgb = rgb_from_fill(slide.background.fill) or (255, 255, 255)
        img = Image.new("RGB", (W_PX, H_PX), bg_rgb)
        draw = ImageDraw.Draw(img)

        for sh_idx, sh in enumerate(slide.shapes):
            x = sh.left * emu_to_px
            y = sh.top * emu_to_px
            w = sh.width * emu_to_px
            h = sh.height * emu_to_px

            if x < -2 or y < -2 or (x + w) > W_PX + 2 or (y + h) > H_PX + 2:
                warnings.append(f"[Slide {s_idx}] OUT_OF_BOUNDS shape#{sh_idx}: ({x:.0f},{y:.0f},{w:.0f},{h:.0f})")

            if sh.shape_type == MSO_SHAPE_TYPE.PICTURE:
                pic_img = Image.open(io.BytesIO(sh.image.blob)).convert("RGB")
                pic_img = pic_img.resize((max(1, int(round(w))), max(1, int(round(h)))), Image.LANCZOS)
                img.paste(pic_img, (int(round(x)), int(round(y))))
                continue

            if sh.shape_type == MSO_SHAPE_TYPE.TABLE:
                tbl = sh.table
                cy = y
                for r_i, row in enumerate(tbl.rows):
                    rh = row.height * emu_to_px
                    cx = x
                    for c_i, cell in enumerate(row.cells):
                        cw = tbl.columns[c_i].width * emu_to_px
                        c_fill = rgb_from_fill(cell.fill) or (255, 255, 255)
                        draw.rectangle([cx, cy, cx + cw, cy + rh], fill=c_fill, outline=(205, 200, 190), width=1)
                        draw_text_frame(
                            draw, cell.text_frame, cx, cy, cw, rh, emu_to_px, s_idx, warnings, f"table({r_i},{c_i})"
                        )
                        cx += cw
                    cy += rh
                continue

            # AutoShape or TextBox
            fill_rgb = rgb_from_fill(sh.fill)
            line_rgb, line_w = rgb_from_line(sh.line) if hasattr(sh, "line") else (None, 0)

            if fill_rgb or line_rgb:
                is_round = False
                is_arrow = None
                try:
                    if sh.auto_shape_type == MSO_SHAPE.ROUNDED_RECTANGLE:
                        is_round = True
                    elif sh.auto_shape_type == MSO_SHAPE.RIGHT_ARROW:
                        is_arrow = "right"
                    elif sh.auto_shape_type == MSO_SHAPE.LEFT_ARROW:
                        is_arrow = "left"
                    elif sh.auto_shape_type == MSO_SHAPE.LEFT_RIGHT_ARROW:
                        is_arrow = "lr"
                except Exception:
                    pass

                if is_arrow == "right":
                    pts = [
                        (x, y + h * 0.25), (x + w * 0.62, y + h * 0.25), (x + w * 0.62, y),
                        (x + w, y + h * 0.5), (x + w * 0.62, y + h), (x + w * 0.62, y + h * 0.75),
                        (x, y + h * 0.75),
                    ]
                    draw.polygon(pts, fill=fill_rgb, outline=line_rgb)
                elif is_arrow == "left":
                    pts = [
                        (x + w, y + h * 0.25), (x + w * 0.38, y + h * 0.25), (x + w * 0.38, y),
                        (x, y + h * 0.5), (x + w * 0.38, y + h), (x + w * 0.38, y + h * 0.75),
                        (x + w, y + h * 0.75),
                    ]
                    draw.polygon(pts, fill=fill_rgb, outline=line_rgb)
                elif is_arrow == "lr":
                    pts = [
                        (x, y + h * 0.5), (x + w * 0.18, y), (x + w * 0.18, y + h * 0.28),
                        (x + w * 0.82, y + h * 0.28), (x + w * 0.82, y), (x + w, y + h * 0.5),
                        (x + w * 0.82, y + h), (x + w * 0.82, y + h * 0.72), (x + w * 0.18, y + h * 0.72),
                        (x + w * 0.18, y + h),
                    ]
                    draw.polygon(pts, fill=fill_rgb, outline=line_rgb)
                elif is_round:
                    rad = min(w, h) * 0.12
                    try:
                        adj = float(sh.adjustments[0])
                        rad = min(w, h) * min(0.5, adj)
                    except Exception:
                        pass
                    draw.rounded_rectangle([x, y, x + w, y + h], radius=rad, fill=fill_rgb, outline=line_rgb, width=line_w)
                else:
                    draw.rectangle([x, y, x + w, y + h], fill=fill_rgb, outline=line_rgb, width=line_w)

            if sh.has_text_frame and sh.text_frame.text.strip():
                draw_text_frame(draw, sh.text_frame, x, y, w, h, emu_to_px, s_idx, warnings, f"shape#{sh_idx}")

        out_png = os.path.join(OUT_DIR, f"slide_{s_idx:02d}.png")
        img.save(out_png)
        print(f"Rendered {out_png}")

    print("\n=== LAYOUT AUDIT ===")
    if not warnings:
        print("0 warnings! All text fits cleanly inside bounds.")
    else:
        for w in warnings:
            print(w)


if __name__ == "__main__":
    render_all()
