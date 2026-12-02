"""Local AI through Ollama (http://localhost:11434). No data leaves your PC."""
from __future__ import annotations

import base64
import json
import re

import cv2
import numpy as np
import requests


def _b64_jpeg(path: str, size: int = 1024) -> str:
    img = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_UNCHANGED)
    if img.ndim == 3 and img.shape[2] == 4:
        a = img[:, :, 3:4].astype(np.float32) / 255
        img = (img[:, :, :3] * a + 255 * (1 - a)).astype(np.uint8)
    h, w = img.shape[:2]
    s = min(1.0, size / max(h, w))
    if s < 1:
        img = cv2.resize(img, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
    return base64.b64encode(cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes()).decode()


def _parse_json(text: str) -> dict:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            return json.loads(m.group(0))
        raise


def chat(cfg: dict, model: str, prompt: str, images: list[str] | None = None, as_json: bool = True) -> dict | str:
    o = cfg["ollama"]
    msg = {"role": "user", "content": prompt}
    if images:
        msg["images"] = images
    body = {"model": model, "messages": [msg], "stream": False, "options": {"temperature": 0.1}}
    if as_json:
        body["format"] = "json"
    r = requests.post(o["url"].rstrip("/") + "/api/chat", json=body, timeout=o.get("timeout", 600))
    if r.status_code == 404:
        raise RuntimeError(f"Ollama does not have the model '{model}'. Run:  ollama pull {model}")
    r.raise_for_status()
    content = r.json()["message"]["content"]
    return _parse_json(content) if as_json else content


def status(cfg: dict) -> dict:
    o = cfg["ollama"]
    try:
        r = requests.get(o["url"].rstrip("/") + "/api/tags", timeout=4)
        r.raise_for_status()
        names = [m["name"] for m in r.json().get("models", [])]
        have = lambda n: any(x == n or x.split(":")[0] == n or x == n + ":latest" for x in names)
        missing = [m for m in {o["vision_model"], o["text_model"]} if not have(m)]
        if missing:
            return {"ok": False, "msg": "Model missing. Run: " + " && ".join(f"ollama pull {m}" for m in missing)}
        return {"ok": True, "msg": f"Ollama ready ({o['vision_model']})"}
    except Exception:
        return {"ok": False, "msg": "Ollama is not running. Start the Ollama app."}


IDENTIFY_PROMPT = """You are a numismatist. The images show the two sides of one {kind}.
Read everything you can see and identify it. Reply ONLY with JSON in this shape:
{{
 "country": "issuing country or state, in English",
 "denomination": "face value with unit, e.g. '10 lei' or '2 Mark'",
 "year": "year shown, or '' if not visible",
 "mint_mark": "",
 "legend_front": "text visible on the first image, as written",
 "legend_back": "text visible on the second image, as written",
 "material_guess": "gold|silver|bronze|brass|cupronickel|aluminium|bimetal|paper|unknown",
 "ruler_or_period": "",
 "description": "one short sentence describing the design",
 "search_queries": ["2 or 3 short catalogue search strings, most specific first, e.g. 'Romania 10 lei 1930'"],
 "confidence": 0.0
}}
Use '' for anything you cannot read. Do not guess a year that is not visible."""


def identify(cfg: dict, kind: str, image_paths: list[str]) -> dict:
    imgs = [_b64_jpeg(p) for p in image_paths if p]
    out = chat(cfg, cfg["ollama"]["vision_model"], IDENTIFY_PROMPT.format(kind="banknote" if kind == "note" else "coin"), imgs)
    if not isinstance(out, dict):
        raise RuntimeError("The model did not return JSON")
    out.setdefault("search_queries", [])
    return out


HISTORY_PROMPT = """Write a short museum label (2 or 3 paragraphs, 120 to 220 words in total) about this {kind}:
{facts}

Use ONLY the source material below. If the sources do not say something, leave it out; never invent dates,
people, mintages or events. Plain, engaging language for museum visitors. Write in {language}.

SOURCES:
{sources}

Reply ONLY with JSON: {{"paragraphs": ["...", "..."]}}"""


def write_history(cfg: dict, kind: str, facts: str, sources_text: str) -> list[str]:
    lang = {"en": "English", "ro": "Romanian", "fr": "French", "de": "German", "es": "Spanish", "it": "Italian"}.get(cfg["site"].get("language", "en"), "English")
    out = chat(cfg, cfg["ollama"]["text_model"], HISTORY_PROMPT.format(kind="banknote" if kind == "note" else "coin", facts=facts, sources=sources_text[:12000], language=lang))
    paras = out.get("paragraphs", []) if isinstance(out, dict) else []
    return [p.strip() for p in paras if isinstance(p, str) and p.strip()]
