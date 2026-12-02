"""Find and cut out coins (circles) and banknotes (quadrilaterals) from photos.

All coordinates are in pixels of the stored original image (EXIF rotation already applied),
so the admin UI can draw and adjust them directly on that image.
"""
from __future__ import annotations

import cv2
import numpy as np
from PIL import Image, ImageOps

WORK = 1400  # detection runs on a copy at most this many pixels on its long side


def load_oriented(path_in: str, path_out: str) -> tuple[int, int]:
    """Read any photo, apply EXIF rotation, save as high-quality JPEG. Returns (w, h)."""
    with Image.open(path_in) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.save(path_out, "JPEG", quality=95)
        return im.size


def read(path: str) -> np.ndarray:
    # np.fromfile + imdecode works with non-ASCII Windows paths, unlike cv2.imread
    return cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)


def _work_copy(img):
    h, w = img.shape[:2]
    s = min(1.0, WORK / max(h, w))
    small = cv2.resize(img, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA) if s < 1 else img.copy()
    return small, s


def _foreground_mask(small):
    """Pixels that differ from the background colour (estimated from the image border)."""
    lab = cv2.cvtColor(cv2.GaussianBlur(small, (7, 7), 0), cv2.COLOR_BGR2LAB).astype(np.float32)
    b = max(4, min(small.shape[:2]) // 40)
    border = np.concatenate([lab[:b].reshape(-1, 3), lab[-b:].reshape(-1, 3),
                             lab[:, :b].reshape(-1, 3), lab[:, -b:].reshape(-1, 3)])
    bg = np.median(border, axis=0)
    dist = np.linalg.norm(lab - bg, axis=2)
    dist = cv2.normalize(dist, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
    _, mask = cv2.threshold(dist, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    k = max(3, min(small.shape[:2]) // 120) | 1
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=3)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel, iterations=2)
    # fill holes so a coin with a dark centre still counts as one blob
    cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    filled = np.zeros_like(mask)
    cv2.drawContours(filled, cnts, -1, 255, cv2.FILLED)
    return filled


def _gradient(small):
    """Colour edge strength (Lab), so a coin edge shows even where brightness matches the background."""
    lab = cv2.cvtColor(cv2.GaussianBlur(small, (5, 5), 0), cv2.COLOR_BGR2LAB).astype(np.float32)
    gx = cv2.Sobel(lab, cv2.CV_32F, 1, 0)
    gy = cv2.Sobel(lab, cv2.CV_32F, 0, 1)
    return np.sqrt((gx * gx + gy * gy).sum(axis=2))


def _refine_circle(grad, cx, cy, r):
    """Snap to the sharpest circular edge near the first guess.

    The blob outline often includes the coin's shadow; the real rim is the strongest edge,
    usually slightly inside, so we search a little inward and around the centre.
    """
    H, W = grad.shape
    a = np.linspace(0, 2 * np.pi, 240, endpoint=False)
    ca, sa = np.cos(a), np.sin(a)
    best, arg = -1.0, (cx, cy, r)
    off = np.linspace(-0.06 * r, 0.06 * r, 9)
    for rr in np.linspace(0.93 * r, 1.02 * r, 12):
        for dx in off:
            for dy in off:
                xs = np.clip((cx + dx + rr * ca).astype(int), 0, W - 1)
                ys = np.clip((cy + dy + rr * sa).astype(int), 0, H - 1)
                v = grad[ys, xs]
                score = np.median(v) + 0.5 * v.mean()  # median: the edge must be strong all the way round
                if score > best:
                    best, arg = score, (cx + dx, cy + dy, rr)
    return float(arg[0]), float(arg[1]), float(arg[2])


def detect_circles(img, max_count: int = 2) -> list[dict]:
    """Return up to max_count coin circles, largest first, then ordered left-to-right."""
    small, s = _work_copy(img)
    H, W = small.shape[:2]
    found = []
    mask = _foreground_mask(small)
    cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for c in cnts:
        area = cv2.contourArea(c)
        if area < 0.01 * W * H:
            continue
        (x, y), r = cv2.minEnclosingCircle(c)
        circ = area / (np.pi * r * r)
        if circ > 0.72:
            r_eq = np.sqrt(area / np.pi)
            found.append({"cx": x, "cy": y, "r": (r + r_eq) / 2, "score": circ, "method": "outline"})
    if not found:
        gray = cv2.medianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), 7)
        m = min(H, W)
        hc = cv2.HoughCircles(gray, cv2.HOUGH_GRADIENT, dp=1.2, minDist=m / 3, param1=120, param2=45,
                              minRadius=int(m / 10), maxRadius=int(m / 1.9))
        if hc is not None:
            for x, y, r in hc[0][:max_count]:
                found.append({"cx": float(x), "cy": float(y), "r": float(r), "score": 0.5, "method": "hough"})
    if not found:
        found.append({"cx": W / 2, "cy": H / 2, "r": min(H, W) * 0.45, "score": 0.0, "method": "guess"})
    found.sort(key=lambda d: -d["r"])
    found = found[:max_count]
    grad = _gradient(small)
    for d in found:
        if d["method"] != "guess":
            d["cx"], d["cy"], d["r"] = _refine_circle(grad, d["cx"], d["cy"], d["r"])
    found.sort(key=lambda d: (d["cx"], d["cy"]))
    for d in found:
        d["cx"] /= s; d["cy"] /= s; d["r"] /= s
        d["shape"] = "circle"; d["rotation"] = 0.0
    return found


def _order(pts):
    pts = np.array(pts, dtype=np.float32)
    s = pts.sum(1); d = np.diff(pts, axis=1).ravel()
    return np.array([pts[np.argmin(s)], pts[np.argmin(d)], pts[np.argmax(s)], pts[np.argmax(d)]], dtype=np.float32)


def detect_quads(img, max_count: int = 2) -> list[dict]:
    """Return up to max_count banknote outlines as 4 corners (tl, tr, br, bl)."""
    small, s = _work_copy(img)
    H, W = small.shape[:2]
    found = []
    mask = _foreground_mask(small)
    cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for c in sorted(cnts, key=cv2.contourArea, reverse=True)[:max_count]:
        if cv2.contourArea(c) < 0.05 * W * H:
            continue
        peri = cv2.arcLength(c, True)
        approx = cv2.approxPolyDP(c, 0.02 * peri, True)
        if len(approx) == 4 and cv2.isContourConvex(approx):
            pts, method = approx.reshape(4, 2), "outline"
        else:
            pts, method = cv2.boxPoints(cv2.minAreaRect(c)), "box"
        found.append({"pts": _order(pts), "method": method})
    if not found:
        m = 0.03
        found.append({"pts": np.array([[W * m, H * m], [W * (1 - m), H * m], [W * (1 - m), H * (1 - m)], [W * m, H * (1 - m)]], np.float32), "method": "guess"})
    found.sort(key=lambda d: (d["pts"][:, 0].min(), d["pts"][:, 1].min()))
    out = []
    for d in found:
        out.append({"shape": "quad", "pts": (d["pts"] / s).round(1).tolist(), "rotation": 0, "method": d["method"]})
    return out


def crop_circle(img, spec: dict, out: int = 2048) -> np.ndarray:
    """Cut a coin to an out x out BGRA image, coin touching the edges, outside transparent."""
    cx, cy, r = spec["cx"], spec["cy"], spec["r"]
    scale = out / (2 * r)
    M = cv2.getRotationMatrix2D((cx, cy), float(spec.get("rotation", 0)), scale)
    M[0, 2] += out / 2 - cx
    M[1, 2] += out / 2 - cy
    rgb = cv2.warpAffine(img, M, (out, out), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    # anti-aliased circular alpha (draw at 4x, downsample)
    big = np.zeros((out * 2, out * 2), np.uint8)
    cv2.circle(big, (out, out), out - 2, 255, -1, lineType=cv2.LINE_AA)
    alpha = cv2.resize(big, (out, out), interpolation=cv2.INTER_AREA)
    return np.dstack([rgb, alpha])


def crop_quad(img, spec: dict, long_side: int = 2048) -> np.ndarray:
    """Flatten a banknote to a rectangle, long side = long_side px. Rotation in steps of 90 degrees."""
    tl, tr, br, bl = [np.array(p, np.float32) for p in spec["pts"]]
    w = max(np.linalg.norm(tr - tl), np.linalg.norm(br - bl))
    h = max(np.linalg.norm(bl - tl), np.linalg.norm(br - tr))
    s = long_side / max(w, h)
    W, H = int(round(w * s)), int(round(h * s))
    M = cv2.getPerspectiveTransform(np.array([tl, tr, br, bl]), np.array([[0, 0], [W - 1, 0], [W - 1, H - 1], [0, H - 1]], np.float32))
    flat = cv2.warpPerspective(img, M, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    k = int(round(float(spec.get("rotation", 0)) / 90)) % 4
    if k:
        flat = np.ascontiguousarray(np.rot90(flat, -k))  # clockwise
    return flat


def detect(img, kind: str, count: int = 1) -> list[dict]:
    return detect_circles(img, count) if kind == "coin" else detect_quads(img, count)


def crop(img, spec: dict) -> np.ndarray:
    return crop_circle(img, spec) if spec["shape"] == "circle" else crop_quad(img, spec)
