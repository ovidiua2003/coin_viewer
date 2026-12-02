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


LANGS = {"en": "English", "ro": "Romanian", "fr": "French", "de": "German", "es": "Spanish", "it": "Italian"}

HISTORY_PROMPT = """You write the label for ONE {kind} in a museum display. Write in {language}.

THE OBJECT (these facts are certain and override anything in the sources):
{facts}

SOURCES, in order of trust:
{sources}

Rules:
- Write about THIS object only. Some sources also describe other coins or notes with the same name
  from other periods (for example older silver issues, or later versions). Leave those out entirely,
  unless one sentence of comparison genuinely helps, and then say clearly it was a different issue.
- The year of this object is the one given above. Do not call any other year the year of this object.
  Years written in a catalogue entry describe the TYPE (all years it was made), not this object.
- Only state a fact if a source states it. No guessing, no invented dates, people, numbers or events.
  If the sources say little, write less: a short accurate label is better than a long one.
- Paragraph 1: what the object is and what its design shows (from the catalogue).
- Paragraph 2 (optional): one or two facts of context about the currency or period that the sources
  give and that apply to this object.
- 60 to 160 words in total. Plain language for visitors, no headings, no lists.

Reply ONLY with JSON: {{"paragraphs": ["...", "..."]}}"""

CHECK_PROMPT = """You are a strict fact-checker for a museum label about ONE {kind}.

THE OBJECT (certain facts):
{facts}

SOURCES:
{sources}

DRAFT LABEL:
{draft}

Check every sentence of the draft. A sentence is wrong if it contradicts the object facts, is not
supported by the sources, or describes a different coin/note (another year, metal or issue) as if
it were this one. Remove or correct wrong sentences using only the sources. Keep correct sentences as
they are. Keep the language ({language}).

Reply ONLY with JSON:
{{"paragraphs": ["corrected label paragraphs"], "removed": ["short note on each thing you removed or changed"]}}"""


def _paras(out) -> list[str]:
    paras = out.get("paragraphs", []) if isinstance(out, dict) else []
    return [p.strip() for p in paras if isinstance(p, str) and p.strip()]


def write_history(cfg: dict, kind: str, facts: str, sources_text: str) -> tuple[list[str], list[str]]:
    """Draft, then a second pass that fact-checks the draft against the same sources."""
    lang = LANGS.get(cfg["site"].get("language", "en"), "English")
    noun = "banknote" if kind == "note" else "coin"
    src = sources_text[:12000]
    model = cfg["ollama"]["text_model"]
    draft = _paras(chat(cfg, model, HISTORY_PROMPT.format(kind=noun, facts=facts, sources=src, language=lang)))
    if not draft:
        return [], []
    try:
        out = chat(cfg, model, CHECK_PROMPT.format(kind=noun, facts=facts, sources=src, draft="\n\n".join(draft), language=lang))
        checked = _paras(out)
        removed = [str(r) for r in (out.get("removed") or []) if r] if isinstance(out, dict) else []
        if checked:
            return checked, removed
    except Exception:
        pass
    return draft, []
