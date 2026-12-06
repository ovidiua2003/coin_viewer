"""Photo colour correction, applied after cropping and before the textures are made.

Settings per side (all optional, 0 = unchanged, saturation 1 = unchanged):
  warmth      -1..1   negative = cooler (removes a yellow/orange cast), positive = warmer
  tint        -1..1   negative = more green, positive = more magenta (removes a green cast)
  exposure    -1..1   brightness, in stops (-1 = half as bright, +1 = twice as bright)
  contrast  -0.5..1
  saturation   0..2   0 = black and white, 1 = unchanged

The admin's live preview (ui/admin.js, applyColour) uses exactly the same maths, so what you
see before pressing Apply is what you get.
"""
from __future__ import annotations

import numpy as np

DEFAULT = {"warmth": 0.0, "tint": 0.0, "exposure": 0.0, "contrast": 0.0, "saturation": 1.0}
LUMA = np.array([0.2126, 0.7152, 0.0722], np.float32)  # R, G, B


def clean(a: dict | None) -> dict:
    out = dict(DEFAULT)
    for k, (lo, hi) in {"warmth": (-1, 1), "tint": (-1, 1), "exposure": (-1, 1), "contrast": (-0.5, 1), "saturation": (0, 2)}.items():
        try:
            out[k] = float(min(hi, max(lo, float((a or {}).get(k, DEFAULT[k])))))
        except (TypeError, ValueError):
            pass
    return out


def is_neutral(a: dict | None) -> bool:
    return clean(a) == DEFAULT


def gains(warmth: float, tint: float) -> np.ndarray:
    """R, G, B multipliers, normalised so overall brightness stays the same."""
    g = np.array([1 + 0.3 * warmth, 1 - 0.3 * tint, 1 - 0.3 * warmth], np.float32)
    return g / float((g * LUMA).sum())


def apply(img: np.ndarray, a: dict | None) -> np.ndarray:
    """img: BGR or BGRA uint8 (OpenCV order). Alpha is left untouched."""
    if is_neutral(a):
        return img
    a = clean(a)
    rgb = img[:, :, 2::-1].astype(np.float32) / 255.0  # BGR -> RGB
    rgb *= gains(a["warmth"], a["tint"])
    rgb *= 2.0 ** a["exposure"]
    rgb = (rgb - 0.5) * (1 + a["contrast"]) + 0.5
    luma = (rgb * LUMA).sum(axis=2, keepdims=True)
    rgb = luma + (rgb - luma) * a["saturation"]
    out = (np.clip(rgb, 0, 1) * 255 + 0.5).astype(np.uint8)[:, :, ::-1]  # back to BGR
    if img.shape[2] == 4:
        out = np.dstack([out, img[:, :, 3]])
    return np.ascontiguousarray(out)


def auto(img: np.ndarray, circle: bool = True) -> dict:
    """Grey-world white balance: find warmth and tint that make the piece neutral on average."""
    rgb = img[:, :, 2::-1].astype(np.float32)
    h, w = rgb.shape[:2]
    mask = np.ones((h, w), bool)
    if circle:
        yy, xx = np.mgrid[:h, :w]
        mask = np.hypot(xx - w / 2, yy - h / 2) < 0.9 * min(h, w) / 2
    px = rgb[mask]
    px = px[(px.max(axis=1) < 250) & (px.min(axis=1) > 15)]
    if len(px) < 100:
        return {"warmth": 0.0, "tint": 0.0}
    R, G, B = px.mean(axis=0)
    warmth = float(np.clip((B - R) / (0.3 * (R + B)), -1, 1))
    target = (1 + 0.3 * warmth) * R
    tint = float(np.clip((1 - target / G) / 0.3, -1, 1))
    return {"warmth": round(warmth, 3), "tint": round(tint, 3)}
