"""Turn cropped photos into web-ready textures for the 3D viewer.

Per side we write:
  full-<hash>.webp    2048 px colour texture (detail view)
  small-<hash>.webp   512 px colour texture (gallery cards)
  normal-<hash>.webp  1024 px relief (normal) map, coins only

File names carry a content hash, so browsers can cache them forever and an
edited photo automatically gets a new name.
"""
from __future__ import annotations

import hashlib
import os

import cv2
import numpy as np


def _save_webp(path_dir: str, stem: str, bgr: np.ndarray, quality: int = 88) -> str:
    ok, buf = cv2.imencode(".webp", bgr, [cv2.IMWRITE_WEBP_QUALITY, quality])
    if not ok:
        raise RuntimeError("WebP encoding failed")
    data = buf.tobytes()
    name = f"{stem}-{hashlib.sha1(data).hexdigest()[:10]}.webp"
    with open(os.path.join(path_dir, name), "wb") as f:
        f.write(data)
    return name


def _ring_color(bgr, alpha):
    h, w = alpha.shape
    yy, xx = np.mgrid[:h, :w]
    d = np.hypot(xx - w / 2, yy - h / 2) / (w / 2)
    ring = (d > 0.86) & (d < 0.97) & (alpha > 200)
    col = bgr[ring].mean(axis=0) if ring.any() else bgr.reshape(-1, 3).mean(axis=0)
    return col, d


RELIEF_DETAIL = {  # denoise strength, finest detail kept (px), dead zone for flat areas
    "soft": (18, 3.5, 0.16),
    "medium": (12, 2.2, 0.12),
    "fine": (7, 1.3, 0.08),
}


def normal_map(bgr: np.ndarray, size: int = 1024, circle: bool = True, detail: str = "soft") -> np.ndarray:
    """Approximate relief from the photo: design edges -> height -> normals.

    Not a true depth scan; raised design is usually brighter than the field, which this
    assumes (the admin 'relief' slider scales it; a negative value inverts it).
    To avoid a grainy look, camera noise and surface texture are removed first:
    non-local-means denoising, an edge-preserving filter, a band-pass that keeps the design
    scale only, and a dead zone that keeps the flat field flat.
    """
    h_den, s_fine, dead = RELIEF_DETAIL.get(detail, RELIEF_DETAIL["soft"])
    img = cv2.resize(bgr, (size, size), interpolation=cv2.INTER_AREA)
    L = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)[:, :, 0]
    L = cv2.fastNlMeansDenoising(L, None, h=h_den, templateWindowSize=7, searchWindowSize=21)
    Lf = cv2.bilateralFilter(L.astype(np.float32) / 255, d=0, sigmaColor=0.1, sigmaSpace=3)
    band = cv2.GaussianBlur(Lf, (0, 0), s_fine) - cv2.GaussianBlur(Lf, (0, 0), size / 28)
    band /= (np.percentile(np.abs(band), 98) + 1e-6)
    band = np.sign(band) * np.maximum(np.abs(band) - dead, 0) / (1 - dead)
    height = (np.tanh(band * 1.2) * 0.35 + 0.5).astype(np.float32)
    height = cv2.GaussianBlur(height, (0, 0), 1.0)
    if circle:
        yy, xx = np.mgrid[:size, :size]
        d = np.hypot(xx - size / 2, yy - size / 2) / (size / 2)
        bevel = np.clip((1.0 - d) / 0.03, 0, 1)  # rounded rim at the very edge
        height = (height * bevel + (1 - bevel) * 0.2).astype(np.float32)
    k = 5.0
    gx = cv2.Sobel(height, cv2.CV_32F, 1, 0, ksize=5) / 16
    gy = cv2.Sobel(height, cv2.CV_32F, 0, 1, ksize=5) / 16
    nx, ny, nz = -gx * k, gy * k, np.ones_like(height)  # OpenGL convention (green = up)
    n = np.sqrt(nx * nx + ny * ny + nz * nz)
    rgb = np.dstack([nx / n, ny / n, nz / n]) * 0.5 + 0.5
    return (rgb[:, :, ::-1] * 255).astype(np.uint8)  # to BGR for OpenCV


def relief_file(bgr: np.ndarray, out_dir: str, prefix: str, detail: str = "soft") -> str:
    return _save_webp(out_dir, f"{prefix}-normal", normal_map(bgr, detail=detail), 92)


def coin_textures(bgra: np.ndarray, out_dir: str, prefix: str, detail: str = "soft") -> dict:
    os.makedirs(out_dir, exist_ok=True)
    bgr, alpha = bgra[:, :, :3].copy(), bgra[:, :, 3]
    col, d = _ring_color(bgr, alpha)
    bgr[alpha < 128] = col  # no dark halo when the texture is mipmapped
    full = _save_webp(out_dir, f"{prefix}-full", bgr, 90)
    small = _save_webp(out_dir, f"{prefix}-small", cv2.resize(bgr, (512, 512), interpolation=cv2.INTER_AREA), 85)
    normal = relief_file(bgr, out_dir, prefix, detail)
    hex_col = "#%02x%02x%02x" % tuple(int(c) for c in col[::-1])
    return {"full": full, "small": small, "normal": normal, "edgeColor": hex_col}


def note_textures(bgr: np.ndarray, out_dir: str, prefix: str) -> dict:
    os.makedirs(out_dir, exist_ok=True)
    h, w = bgr.shape[:2]
    full = _save_webp(out_dir, f"{prefix}-full", bgr, 90)
    s = 768 / max(h, w)
    small = _save_webp(out_dir, f"{prefix}-small", cv2.resize(bgr, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA), 85)
    return {"full": full, "small": small, "aspect": round(h / w, 4)}


def preview_jpeg(bgr_or_bgra: np.ndarray, path: str, size: int = 400) -> None:
    img = bgr_or_bgra
    if img.shape[2] == 4:
        a = img[:, :, 3:4].astype(np.float32) / 255
        img = (img[:, :, :3] * a + 40 * (1 - a)).astype(np.uint8)
    h, w = img.shape[:2]
    s = size / max(h, w)
    cv2.imencode(".jpg", cv2.resize(img, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tofile(path)
