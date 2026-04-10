"""
Poster renderer — matches the layout from assets/references/.

Layout system (derived from user_1..user_5 reference posters):
  1. Base slot positions are fractions of the portrait canvas (same 9:16 as
     the 1350×2400 reference JPEGs). 4-up slots are the median inner photo
     bounds measured from those references; 2/3-up reuse those tiles where
     possible, with a larger hero for 2-up only.
  2. Before rendering, the header ("Your date with [Name]") and Ditto brand
     are measured in pixels.  Slot positions are then *adjusted* so that no
     photo sits behind either text zone — the background is always visible
     behind the text, matching the reference posters.
  3. Polaroids are painted in a defined z-order (NOT simply ascending slot
     number): for 4-up the order is 1→3→2→4 so that the center-left photo
     overlaps the top-right one, and the hero covers everything.
  4. Text is painted on top of everything with stroke outlines.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from poster.config import CANVAS_HEIGHT, CANVAS_WIDTH
from poster.crop import smart_crop_to_aspect
from poster.io_util import load_image_rgb
from poster.models import PosterAnalysis, SelectedImage

# ── Typography sizes ─────────────────────────────────────────────────────
# Clean sans stack (dating-app / social UI): semibold subtitle + bold name.
HEADER_TITLE_PX = 46
HEADER_NAME_PX = 124
DITTO_BRAND_PX = 54

TEXT_LEFT_PAD = 48
TEXT_TOP_PAD = 48

TEXT_GAP = 28

# Extra margin for halo + stroke when measuring layout vs photos
_HEADER_INK_PAD_PX = 10
_DITTO_INK_PAD_PX = 8
# Halo draws past stroke bbox; keep name baseline clear of subtitle glow
_HEADER_SUBTITLE_HALO_BELOW_PX = 5

# Polaroid frame — fixed px so every tile gets the same border thickness
# (margins were previously scaled from slot width, which made small tiles look different.)
POLAROID_SIDE_MARGIN_PX = max(14, int(round(CANVAS_WIDTH * 0.024)))
POLAROID_BOTTOM_MARGIN_PX = int(round(POLAROID_SIDE_MARGIN_PX * 3.0))

# ── Base layout (fractions of canvas width × height) ───────────────────
# (left_frac, top_frac, width_frac, height_frac)
# _adjust_layout_for_text() translates slots when text boxes overlap a tile.

_BASE_1UP: dict[int, tuple[float, float, float, float]] = {
    1: (0.02, 0.10, 0.96, 0.80),
}
# 2-up: same TR as references; hero enlarged (refs are 4-up only).
_BASE_2UP: dict[int, tuple[float, float, float, float]] = {
    1: (0.476, 0.080, 0.493, 0.341),
    2: (0.000, 0.450, 0.680, 0.530),
}
# 3-up: TR + ML + BL hero — same three tiles as the 4-up reference collage.
_BASE_3UP: dict[int, tuple[float, float, float, float]] = {
    1: (0.476, 0.080, 0.493, 0.341),
    2: (0.043, 0.195, 0.533, 0.366),
    3: (0.000, 0.559, 0.590, 0.361),
}
# 4-up: median inner photo rects from assets/references/user_1..user_5.jpg
# (CV threshold on non-white matte; slot IDs = TR, ML, BR, BL hero).
_BASE_4UP: dict[int, tuple[float, float, float, float]] = {
    1: (0.476, 0.080, 0.493, 0.341),
    2: (0.043, 0.195, 0.533, 0.366),
    3: (0.510, 0.410, 0.490, 0.419),
    4: (0.000, 0.559, 0.590, 0.361),
}

_BASE_LAYOUTS: dict[int, dict[int, tuple[float, float, float, float]]] = {
    1: _BASE_1UP,
    2: _BASE_2UP,
    3: _BASE_3UP,
    4: _BASE_4UP,
}

# Back-to-front paint order per layout count.
# For 4-up: slot 1 (TR) first, then 3 (BR), then 2 (CL), then 4 (hero).
_PAINT_ORDER: dict[int, tuple[int, ...]] = {
    1: (1,),
    2: (1, 2),
    3: (1, 2, 3),
    4: (1, 3, 2, 4),
}

# ── Role → visual slot mapping ──────────────────────────────────────────
_FOUR_UP_ROLE_TO_SLOT: dict[str, int] = {
    "lifestyle": 1, "body": 2, "group": 3, "hero": 4,
}
_THREE_UP_ROLE_TO_SLOT: dict[str, int] = {
    "body": 2, "lifestyle": 1, "group": 1, "hero": 3,
}
_TWO_UP_ROLE_TO_SLOT: dict[str, int] = {
    "body": 1, "lifestyle": 1, "group": 1, "hero": 2,
}


# ── Slot-mapping helpers ────────────────────────────────────────────────

def _map_positions_to_slots(
    selected: list[SelectedImage],
    role_to_slot: dict[str, int],
    slot_ids: tuple[int, ...],
) -> dict[int, int]:
    items = sorted(selected, key=lambda s: s.position)
    pos_to_slot: dict[int, int] = {}
    used: set[int] = set()
    for s in items:
        r = (s.role or "other").lower()
        pref = role_to_slot.get(r)
        if pref is not None and pref in slot_ids and pref not in used:
            pos_to_slot[s.position] = pref
            used.add(pref)
    free = [i for i in slot_ids if i not in used]
    for s in items:
        if s.position not in pos_to_slot and free:
            pos_to_slot[s.position] = free.pop(0)
    return pos_to_slot


def _visual_slot_map(selected: list[SelectedImage], k: int) -> tuple[dict[int, int], int]:
    if k == 4:
        return _map_positions_to_slots(selected, _FOUR_UP_ROLE_TO_SLOT, (1, 2, 3, 4)), 4
    if k == 3:
        return _map_positions_to_slots(selected, _THREE_UP_ROLE_TO_SLOT, (1, 2, 3)), 3
    if k == 2:
        return _map_positions_to_slots(selected, _TWO_UP_ROLE_TO_SLOT, (1, 2)), 2
    return {s.position: s.position for s in selected}, max(s.position for s in selected)


# ── Crop biases ─────────────────────────────────────────────────────────

def _layering_crop_biases(
    num_tiles: int, visual_slot: int, max_slot: int,
) -> tuple[float, float]:
    """(face_vertical_bias, face_horizontal_bias) — push face toward visible corner.

    Slot 1 (TR, backmost): face toward upper-right (away from CL overlap).
    Slot 2 (CL): face toward upper-left (away from hero overlap below).
    Slot 3 (BR): face toward right (away from hero overlap on left).
    Slot 4 (BL hero, frontmost): face centered / slightly up.
    """
    if visual_slot == max_slot:
        return (0.34, 0.50)
    if num_tiles == 4:
        return {
            1: (0.24, 0.56),
            2: (0.28, 0.42),
            3: (0.30, 0.68),
        }.get(visual_slot, (0.32, 0.50))
    if num_tiles == 3:
        return {1: (0.24, 0.56), 2: (0.28, 0.42)}.get(visual_slot, (0.32, 0.50))
    if num_tiles == 2:
        return {1: (0.26, 0.50)}.get(visual_slot, (0.34, 0.50))
    return (0.34, 0.50)


# ── Tilt ────────────────────────────────────────────────────────────────

def _angle_for(user_id: str, visual_slot: int, *, num_tiles: int) -> float:
    """Alternating CW/CCW tilt (~3-5°) with small per-user jitter.

    In Pillow positive angle = CCW rotation.
    Reference posters: odd slots (1 TR, 3 BR) tilt CW (negative),
    even slots (2 CL, 4 hero) tilt CCW (positive).
    """
    h = hashlib.sha256(f"{user_id}:k{num_tiles}:s{visual_slot}".encode()).hexdigest()
    jitter = (int(h[:8], 16) % 161) / 100.0 - 0.8
    if num_tiles == 1:
        return jitter
    sign = -1.0 if visual_slot % 2 == 1 else 1.0
    bases = {
        4: (3.6, 4.2, 3.8, 3.2),
        3: (3.8, 4.0, 3.0),
        2: (3.5, 3.0),
    }
    b = bases.get(num_tiles, (3.5,))
    base = b[visual_slot - 1] if 1 <= visual_slot <= len(b) else 3.5
    return sign * (base + jitter)


# ── Font loaders ────────────────────────────────────────────────────────

def _load_sans(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for n in ("segoeui.ttf", "Segoe UI.ttf", "arial.ttf", "Arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(n, size)
        except OSError:
            pass
    return ImageFont.load_default()


def _load_sans_bold(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for n in ("arialbd.ttf", "Arial Bold.ttf", "segoeuib.ttf",
              "Segoe UI Bold.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(n, size)
        except OSError:
            pass
    return _load_sans(size)


def _load_sans_semibold(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Subtitle weight — readable but lighter than the name (Segoe / Arial on Windows)."""
    for n in (
        "segoeuisb.ttf",
        "Segoe UI Semibold.ttf",
        "seguisb.ttf",
        "arial.ttf",
        "Arial.ttf",
        "segoeui.ttf",
        "Segoe UI.ttf",
        "DejaVuSans.ttf",
    ):
        try:
            return ImageFont.truetype(n, size)
        except OSError:
            pass
    return _load_sans_bold(max(size - 2, 12))


def _load_serif(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for n in ("GARA.TTF", "garamond.ttf", "Garamond.ttf",
              "pala.ttf", "Palatino Linotype.ttf",
              "georgia.ttf", "Georgia.ttf",
              "times.ttf", "Times New Roman.ttf", "DejaVuSerif.ttf"):
        try:
            return ImageFont.truetype(n, size)
        except OSError:
            pass
    return _load_sans(size)


def _load_serif_bold(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Bold serif for the name line — matches reference weight (e.g. user_5.jpg)."""
    for n in (
        "georgiab.ttf",
        "Georgia Bold.ttf",
        "timesbd.ttf",
        "Times New Roman Bold.ttf",
        "palab.ttf",
        "Palatino Linotype Bold.ttf",
        "GARABD.TTF",
        "DejaVuSerif-Bold.ttf",
    ):
        try:
            return ImageFont.truetype(n, size)
        except OSError:
            pass
    return _load_serif(size)


def _load_serif_italic(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Italic serif for the subtitle — pairs with bold name; no sans on typical Windows/macOS."""
    for n in (
        "GARAIT.TTF",
        "GARAIT.TTC",
        "palai.ttf",
        "Palatino Linotype Italic.ttf",
        "georgiai.ttf",
        "Georgia Italic.ttf",
        "timesi.ttf",
        "Times New Roman Italic.ttf",
        "DejaVuSerif-Italic.ttf",
    ):
        try:
            return ImageFont.truetype(n, size)
        except OSError:
            pass
    return _load_serif(size)


# ── Text-zone measurement ──────────────────────────────────────────────

def _measure_header(name: str) -> tuple[int, int]:
    """Return (right_px, bottom_px) of the header text block including padding."""
    scratch = Image.new("RGBA", (CANVAS_WIDTH, CANVAS_HEIGHT))
    draw = ImageDraw.Draw(scratch)
    tf = _load_sans_semibold(HEADER_TITLE_PX)
    nf = _load_sans_bold(HEADER_NAME_PX)
    title_sw, name_sw = 3, 4
    tbb = draw.textbbox((TEXT_LEFT_PAD, TEXT_TOP_PAD), "Your date with",
                        font=tf, stroke_width=title_sw)
    name_y = tbb[3] + 6 + _HEADER_SUBTITLE_HALO_BELOW_PX
    nbb = draw.textbbox((TEXT_LEFT_PAD, name_y), name,
                        font=nf, stroke_width=name_sw)
    pad = _HEADER_INK_PAD_PX
    right = max(tbb[2], nbb[2]) + pad
    bottom = nbb[3] + pad
    return right, bottom


def _measure_ditto() -> tuple[int, int]:
    """Return (left_px, top_px) of the Ditto brand block including padding."""
    scratch = Image.new("RGBA", (CANVAS_WIDTH, CANVAS_HEIGHT))
    draw = ImageDraw.Draw(scratch)
    f = _load_sans_bold(DITTO_BRAND_PX)
    ditto_sw = 3
    bb = draw.textbbox((0, 0), "Ditto", font=f, stroke_width=ditto_sw)
    bw, bh = bb[2] - bb[0], bb[3] - bb[1]
    m = _DITTO_INK_PAD_PX
    return CANVAS_WIDTH - bw - 36 - m, CANVAS_HEIGHT - bh - 36 - m


# ── Layout adjustment ──────────────────────────────────────────────────

def _adjust_layout_for_text(
    base: dict[int, tuple[float, float, float, float]],
    k: int,
    header_right: int,
    header_bottom: int,
    ditto_left: int,
    ditto_top: int,
) -> dict[int, tuple[float, float, float, float]]:
    """
    Shift slot positions so no photo sits behind the header or Ditto zones.

    Uses translation only (same width/height fractions as the base layout) so
    tile proportions stay identical across users; only position changes when
    the measured text box is larger than the reference assumed.
    """
    cw, ch = CANVAS_WIDTH, CANVAS_HEIGHT
    out = dict(base)

    if k <= 1:
        return out

    min_left = (header_right + TEXT_GAP) / cw
    min_top_frac = (header_bottom + TEXT_GAP) / ch

    def _rect_px(slot: tuple[float, float, float, float]) -> tuple[int, int, int, int]:
        xf, yf, wf, hf = slot
        return (
            int(xf * cw),
            int(yf * ch),
            int((xf + wf) * cw),
            int((yf + hf) * ch),
        )

    hx1, hy1 = header_right + TEXT_GAP, header_bottom + TEXT_GAP

    # ── Slot 1 (TR): clear header — translate only (keep width/height) ──
    s = out[1]
    if s[0] < min_left:
        out[1] = (min_left, s[1], s[2], s[3])
        s = out[1]
    x0, y0, x1, y1 = _rect_px(s)
    if x0 < hx1 and x1 > TEXT_LEFT_PAD and y0 < hy1 and y1 > TEXT_TOP_PAD:
        dy = (hy1 - y0) / ch
        out[1] = (s[0], s[1] + dy, s[2], s[3])
        s = out[1]

    # ── Slot 2 (ML): top edge below header (translate only) ──
    if 2 in out:
        s2 = out[2]
        if s2[1] < min_top_frac:
            out[2] = (s2[0], min_top_frac, s2[2], s2[3])

    # ── Slot 3 (BR, 4-up): keep out of Ditto corner — nudge left, then up ──
    if k == 4 and 3 in out:
        s = out[3]
        pad = TEXT_GAP
        for _ in range(8):
            right_edge = (s[0] + s[2]) * cw
            bottom_edge = (s[1] + s[3]) * ch
            overlap = right_edge > ditto_left - pad and bottom_edge > ditto_top - pad
            if not overlap:
                break
            # Prefer sliding left; reference keeps tile size constant.
            step = 0.012
            if s[0] > step:
                s = (s[0] - step, s[1], s[2], s[3])
            elif s[1] > min_top_frac:
                s = (s[0], s[1] - step, s[2], s[3])
            else:
                break
        out[3] = s

    return out


# ── Safe compositing (edge bleed) ──────────────────────────────────────

def _safe_alpha_composite(canvas: Image.Image, src: Image.Image, x: int, y: int) -> None:
    cw, ch = canvas.size
    sw, sh = src.size
    sx0, sy0 = max(0, -x), max(0, -y)
    sx1, sy1 = min(sw, cw - x), min(sh, ch - y)
    if sx0 >= sx1 or sy0 >= sy1:
        return
    canvas.alpha_composite(src.crop((sx0, sy0, sx1, sy1)), (max(0, x), max(0, y)))


# ── Polaroid card ──────────────────────────────────────────────────────

def _build_polaroid(
    photo: Image.Image, slot_w: int, slot_h: int, angle: float,
) -> Image.Image:
    photo = photo.resize((slot_w, slot_h), Image.Resampling.LANCZOS)
    side = POLAROID_SIDE_MARGIN_PX
    bottom = POLAROID_BOTTOM_MARGIN_PX
    tw, th = slot_w + 2 * side, slot_h + POLAROID_SIDE_MARGIN_PX + bottom
    card = Image.new("RGBA", (tw, th), (255, 255, 255, 255))
    card.paste(photo, (side, POLAROID_SIDE_MARGIN_PX))
    return card.rotate(angle, expand=True, fillcolor=(0, 0, 0, 0),
                       resample=Image.Resampling.BICUBIC)


_SHADOW_OFFSET = 8
_SHADOW_BLUR = 12
_SHADOW_ALPHA = 50


def _paste_polaroid(
    canvas: Image.Image, photo: Image.Image, box: tuple[int, int, int, int], angle: float,
) -> None:
    x0, y0, x1, y1 = box
    sw, sh = abs(x1 - x0), abs(y1 - y0)
    tile = _build_polaroid(photo, max(1, sw), max(1, sh), angle)
    pw, ph = tile.size
    cx = (x0 + x1) // 2 - pw // 2
    cy = (y0 + y1) // 2 - ph // 2

    alpha = tile.split()[3]
    shadow = Image.new("RGBA", tile.size, (0, 0, 0, 0))
    shadow.paste(Image.new("RGBA", tile.size, (0, 0, 0, _SHADOW_ALPHA)), mask=alpha)
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=_SHADOW_BLUR))
    _safe_alpha_composite(canvas, shadow, cx + _SHADOW_OFFSET, cy + _SHADOW_OFFSET)

    _safe_alpha_composite(canvas, tile, cx, cy)


# ── Background + grain ─────────────────────────────────────────────────

def _cover_background(bg: Image.Image, cw: int, ch: int) -> Image.Image:
    bw, bh = bg.size
    scale = max(cw / bw, ch / bh)
    nw, nh = int(bw * scale), int(bh * scale)
    bg = bg.resize((nw, nh), Image.Resampling.LANCZOS)
    l, t = (nw - cw) // 2, (nh - ch) // 2
    return bg.crop((l, t, l + cw, t + ch))


def _film_grain(rgba: Image.Image, strength: int = 10, seed: int | None = None) -> Image.Image:
    arr = np.array(rgba.convert("RGBA"))
    h, w = arr.shape[:2]
    rng = np.random.default_rng(seed) if seed is not None else np.random.default_rng()
    n = rng.integers(-strength, strength, size=(h, w, 3), dtype=np.int16)
    arr[:, :, :3] = np.clip(arr[:, :, :3].astype(np.int16) + n, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


# ── Text drawing ───────────────────────────────────────────────────────

def _draw_legible_text(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    *,
    stroke_width: int,
) -> None:
    """White fill + heavy stroke + soft offset shadow + halo for noisy backgrounds."""
    x, y = xy
    draw.text((x + 3, y + 3), text, fill=(0, 0, 0, 140), font=font)
    draw.text((x + 2, y + 2), text, fill=(0, 0, 0, 90), font=font)
    for r in (2, 3, 4):
        for dx, dy in (
            (r, 0), (-r, 0), (0, r), (0, -r),
            (r, r), (r, -r), (-r, r), (-r, -r),
        ):
            draw.text((x + dx, y + dy), text, fill=(0, 0, 0, 190), font=font)
    draw.text(
        (x, y), text, fill=(255, 255, 255, 255), font=font,
        stroke_width=stroke_width, stroke_fill=(0, 0, 0, 255),
    )


def _draw_header_top_left(canvas: Image.Image, title: str, name: str) -> None:
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    tf = _load_sans_semibold(HEADER_TITLE_PX)
    nf = _load_sans_bold(HEADER_NAME_PX)
    title_sw, name_sw = 3, 4

    tx, ty = TEXT_LEFT_PAD, TEXT_TOP_PAD
    _draw_legible_text(draw, (tx, ty), title, tf, stroke_width=title_sw)

    tbb = draw.textbbox((tx, ty), title, font=tf, stroke_width=title_sw)
    name_y = tbb[3] + 6 + _HEADER_SUBTITLE_HALO_BELOW_PX
    _draw_legible_text(draw, (TEXT_LEFT_PAD, name_y), name, nf, stroke_width=name_sw)
    canvas.alpha_composite(overlay)


def _draw_ditto_bottom_right(canvas: Image.Image) -> None:
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    f = _load_sans_bold(DITTO_BRAND_PX)
    ditto_sw = 3
    bb = draw.textbbox((0, 0), "Ditto", font=f, stroke_width=ditto_sw)
    bw, bh = bb[2] - bb[0], bb[3] - bb[1]
    m = _DITTO_INK_PAD_PX
    x, y = CANVAS_WIDTH - bw - 36 - m, CANVAS_HEIGHT - bh - 36 - m
    _draw_legible_text(draw, (x, y), "Ditto", f, stroke_width=ditto_sw)
    canvas.alpha_composite(overlay)


# ── Main render ────────────────────────────────────────────────────────

def render_poster(
    user_dir: Path,
    analysis: PosterAnalysis,
    background_path: Path,
    output_path: Path | None = None,
) -> Image.Image:
    photos = sorted(
        [p for p in user_dir.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}],
        key=lambda x: x.name.lower(),
    )
    index_to_path = {i: p for i, p in enumerate(photos)}
    cw, ch = CANVAS_WIDTH, CANVAS_HEIGHT

    # Background
    bg = _cover_background(load_image_rgb(background_path), cw, ch).convert("RGBA")
    bg = _film_grain(bg, strength=9,
                     seed=int(hashlib.sha256(analysis.user.encode()).hexdigest()[:8], 16))
    canvas = Image.new("RGBA", (cw, ch))
    canvas.paste(bg, (0, 0))

    # Read display name
    meta_path = user_dir / "metadata.md"
    display_name = "Someone"
    if meta_path.exists():
        from poster.metadata import parse_metadata, user_display_name
        display_name = user_display_name(parse_metadata(meta_path))

    # Measure text zones
    hdr_right, hdr_bottom = _measure_header(display_name)
    dit_left, dit_top = _measure_ditto()

    # Build adjusted layout
    k = len(analysis.selected_images)
    base = dict(_BASE_LAYOUTS.get(k, _BASE_4UP))
    layout = _adjust_layout_for_text(base, k, hdr_right, hdr_bottom, dit_left, dit_top)

    pos_to_visual, max_vis = _visual_slot_map(analysis.selected_images, k)

    visual_to_sel: dict[int, SelectedImage] = {
        pos_to_visual[s.position]: s for s in analysis.selected_images
    }
    paint_order = _PAINT_ORDER.get(k, tuple(range(1, k + 1)))

    for vid in paint_order:
        s = visual_to_sel.get(vid)
        if s is None:
            continue
        slot = layout.get(vid)
        if not slot:
            continue
        xf, yf, wf, hf = slot
        box = (int(xf * cw), int(yf * ch), int((xf + wf) * cw), int((yf + hf) * ch))
        path = index_to_path.get(s.index)
        if not path:
            continue
        raw = load_image_rgb(path)
        aspect = abs(box[2] - box[0]) / max(1, abs(box[3] - box[1]))
        vb, hb = _layering_crop_biases(k, vid, max_vis)
        cropped = smart_crop_to_aspect(raw, aspect, face_vertical_bias=vb, face_horizontal_bias=hb)
        angle = _angle_for(analysis.user, vid, num_tiles=k)
        _paste_polaroid(canvas, cropped, box, angle)

    # Text on top — always readable
    _draw_header_top_left(canvas, "Your date with", display_name)
    _draw_ditto_bottom_right(canvas)

    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        canvas.convert("RGB").save(output_path, format="PNG", optimize=True)
    return canvas


def render_from_selection(
    user_dir: Path,
    selected: list[SelectedImage],
    background_name: str,
    user_id: str,
    photo_filenames: list[str],
    background_path: Path,
    output_path: Path | None = None,
) -> Image.Image:
    analysis = PosterAnalysis(
        user=user_id,
        selected_images=selected,
        rejected_images=[],
        background=background_name,
        layout=f"{len(selected)}-image",  # type: ignore[arg-type]
        photo_filenames=photo_filenames,
    )
    return render_poster(user_dir, analysis, background_path, output_path)
