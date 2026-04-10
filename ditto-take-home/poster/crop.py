from __future__ import annotations

import cv2
import numpy as np
from PIL import Image

# Lazy cascade load
_cascade: cv2.CascadeClassifier | None = None


def _get_cascade() -> cv2.CascadeClassifier:
    global _cascade
    if _cascade is None:
        path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        _cascade = cv2.CascadeClassifier(path)
    return _cascade


def _largest_face_rect(rgb: Image.Image) -> tuple[int, int, int, int] | None:
    """Largest face as (x, y, w, h) in pixels, or None."""
    arr = np.asarray(rgb.convert("RGB"))
    gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)
    cascade = _get_cascade()
    faces = cascade.detectMultiScale(gray, 1.08, minNeighbors=4, minSize=(40, 40))
    if len(faces) == 0:
        return None
    areas = [w * h for (_, _, w, h) in faces]
    i = int(np.argmax(areas))
    x, y, w, h = faces[i]
    return (int(x), int(y), int(w), int(h))


def _strip_letterbox(
    im: Image.Image, threshold: int = 20, min_run: int = 6,
) -> Image.Image:
    """Remove solid near-black bars from edges (letterboxing / pillarboxing)."""
    arr = np.asarray(im.convert("RGB"))
    h, w = arr.shape[:2]
    if h < min_run * 4 or w < min_run * 4:
        return im

    row_bright = arr.mean(axis=(1, 2))
    col_bright = arr.mean(axis=(0, 2))
    max_trim = 0.30

    top = 0
    while top < int(h * max_trim) and row_bright[top] < threshold:
        top += 1
    if top < min_run:
        top = 0

    bot = h
    while bot > h - int(h * max_trim) and row_bright[bot - 1] < threshold:
        bot -= 1
    if h - bot < min_run:
        bot = h

    left = 0
    while left < int(w * max_trim) and col_bright[left] < threshold:
        left += 1
    if left < min_run:
        left = 0

    right = w
    while right > w - int(w * max_trim) and col_bright[right - 1] < threshold:
        right -= 1
    if w - right < min_run:
        right = w

    if top == 0 and bot == h and left == 0 and right == w:
        return im

    cropped = im.crop((left, top, right, bot))
    if cropped.size[0] < 50 or cropped.size[1] < 50:
        return im
    return cropped


def _expand_rect(
    x: int,
    y: int,
    fw: int,
    fh: int,
    im_w: int,
    im_h: int,
    pad_frac: float = 0.38,
) -> tuple[int, int, int, int]:
    """Pad face box so hair/shoulders stay inside crop; extra above for top of head."""
    pad_x = int(fw * pad_frac)
    pad_y_above = int(fh * (pad_frac + 0.22))
    pad_y_below = int(fh * pad_frac)
    x0 = max(0, x - pad_x)
    y0 = max(0, y - pad_y_above)
    x1 = min(im_w, x + fw + pad_x)
    y1 = min(im_h, y + fh + pad_y_below)
    return (x0, y0, max(1, x1 - x0), max(1, y1 - y0))


def _max_crop_dims(im_w: int, im_h: int, ta: float) -> tuple[int, int]:
    """Largest axis-aligned crop inside image with width/height = ta."""
    opt_cw = im_h * ta
    if opt_cw <= im_w:
        cw = int(round(opt_cw))
        ch = im_h
    else:
        cw = im_w
        ch = max(1, int(round(im_w / ta)))
    return max(1, min(cw, im_w)), max(1, min(ch, im_h))


def _inset_face_from_crop_edges(
    left: int,
    top: int,
    cw: int,
    ch: int,
    fx: int,
    fy: int,
    fw: int,
    fh: int,
    im_w: int,
    im_h: int,
    *,
    edge_frac: float = 0.09,
) -> tuple[int, int]:
    """Nudge crop so the face box is not flush against the crop window (Part A §5)."""
    m = max(3, int(min(cw, ch) * edge_frac))
    l, t = left, top
    for _ in range(32):
        moved = False
        if fx < l + m:
            nl = max(0, fx - m)
            if nl != l:
                l = nl
                moved = True
        if fx + fw > l + cw - m:
            nl = min(max(0, im_w - cw), fx + fw - cw + m)
            if nl != l:
                l = nl
                moved = True
        if fy < t + m:
            nt = max(0, fy - m)
            if nt != t:
                t = nt
                moved = True
        if fy + fh > t + ch - m:
            nt = min(max(0, im_h - ch), fy + fh - ch + m)
            if nt != t:
                t = nt
                moved = True
        if not moved:
            break
    return l, t


def smart_crop_to_aspect(
    im: Image.Image,
    aspect_w_over_h: float,
    *,
    seed_xy: tuple[float, float] | None = None,
    face_vertical_bias: float = 0.35,
    face_horizontal_bias: float = 0.5,
) -> Image.Image:
    """
    Largest crop with aspect ``aspect_w_over_h`` (fill the polaroid slot).

    When a face is detected, the crop is placed so the face (plus padding) stays **inside** the
    window whenever possible, so heads are not cut off—similar to Ditto reference posters.

    ``face_vertical_bias`` / ``face_horizontal_bias`` are the fractional position of the face
    center within the crop (0..1): lower vertical = face nearer the **top** of the print;
    lower horizontal = face nearer the **left**. Use this when layering: tiles painted **under**
    a large hero should bias the subject toward the corner that stays visible after overlap.
    """
    im = _strip_letterbox(im)
    w, h = im.size
    if w <= 0 or h <= 0:
        return im

    ta = aspect_w_over_h
    cw_max, ch_max = _max_crop_dims(w, h, ta)

    face = _largest_face_rect(im)
    if face is None:
        return _crop_centered_heuristic(
            im, cw_max, ch_max, w, h, seed_xy, face_vertical_bias, face_horizontal_bias
        )

    rx, ry, rw, rh = face
    face_area_ratio = (rw * rh) / max(1, w * h)
    # Distant / small face: extra padding so we do not hard-crop to torso only
    pad_frac = 0.60 if face_area_ratio < 0.04 else 0.46 if face_area_ratio < 0.07 else 0.40
    fx, fy, fw, fh = _expand_rect(rx, ry, rw, rh, w, h, pad_frac=pad_frac)

    if fw <= cw_max and fh <= ch_max:
        left_min = max(0, fx + fw - cw_max)
        left_max = min(w - cw_max, fx)
        top_min = max(0, fy + fh - ch_max)
        top_max = min(h - ch_max, fy)
        if left_min <= left_max and top_min <= top_max:
            px = fx + fw / 2.0
            py = fy + fh / 2.0
            ideal_left = px - cw_max * face_horizontal_bias
            ideal_top = py - ch_max * face_vertical_bias
            left = int(round(min(left_max, max(left_min, ideal_left))))
            top = int(round(min(top_max, max(top_min, ideal_top))))
            left, top = _inset_face_from_crop_edges(
                left, top, cw_max, ch_max, rx, ry, rw, rh, w, h
            )
            return im.crop((left, top, left + cw_max, top + ch_max))

    # Face larger than max crop at this aspect, or tight placement: center on subject
    px = fx + fw / 2.0
    py = fy + fh / 2.0
    left = int(round(px - cw_max * face_horizontal_bias))
    top = int(round(py - ch_max * face_vertical_bias))
    left = max(0, min(w - cw_max, left))
    top = max(0, min(h - ch_max, top))
    left, top = _inset_face_from_crop_edges(left, top, cw_max, ch_max, rx, ry, rw, rh, w, h)
    return im.crop((left, top, left + cw_max, top + ch_max))


def _crop_centered_heuristic(
    im: Image.Image,
    cw: int,
    ch: int,
    w: int,
    h: int,
    seed_xy: tuple[float, float] | None,
    face_vertical_bias: float,
    face_horizontal_bias: float,
) -> Image.Image:
    if seed_xy is not None:
        cx, cy = seed_xy
        hb = 0.5
    else:
        cx = 0.5
        if w > h:
            # Landscape: person likely standing in center/lower half — stay centered
            cy = min(0.45, face_vertical_bias + 0.12)
        else:
            # Portrait: head typically in upper third — bias up
            cy = min(0.35, face_vertical_bias + 0.06)
        hb = face_horizontal_bias
    px = cx * w
    py = cy * h
    left = int(round(px - cw * hb))
    top = int(round(py - ch * face_vertical_bias))
    left = max(0, min(w - cw, left))
    top = max(0, min(h - ch, top))
    return im.crop((left, top, left + cw, top + ch))
