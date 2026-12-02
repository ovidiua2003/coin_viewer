"""Settings, read from admin/config.toml (copy config.example.toml to start)."""
from __future__ import annotations

import os

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib

ADMIN_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_DIR = os.path.dirname(ADMIN_DIR)
DATA_DIR = os.path.join(ADMIN_DIR, "data")
ITEMS_DIR = os.path.join(DATA_DIR, "items")
VIEWER_DIR = os.path.join(REPO_DIR, "viewer")
UI_DIR = os.path.join(ADMIN_DIR, "ui")

DEFAULTS = {
    "site": {"title": "Coin Collection", "subtitle": "Coins and banknotes in 3D", "language": "en"},
    "ollama": {"url": "http://localhost:11434", "vision_model": "qwen2.5vl:7b", "text_model": "qwen2.5vl:7b", "timeout": 600},
    "numista": {"api_key": "", "lang": "en"},
    "gcs": {"bucket": "", "credentials_file": "", "prefix": "coins/", "public_base_url": ""},
    "publish": {"git_push": True, "branch": "main"},
}


def load() -> dict:
    cfg = {k: dict(v) for k, v in DEFAULTS.items()}
    path = os.path.join(ADMIN_DIR, "config.toml")
    if os.path.exists(path):
        with open(path, "rb") as f:
            user = tomllib.load(f)
        for section, values in user.items():
            cfg.setdefault(section, {}).update(values)
    g = cfg["gcs"]
    if g["bucket"] and not g["public_base_url"]:
        g["public_base_url"] = f"https://storage.googleapis.com/{g['bucket']}"
    if g["credentials_file"] and not os.path.isabs(g["credentials_file"]):
        g["credentials_file"] = os.path.join(ADMIN_DIR, g["credentials_file"])
    if g["prefix"] and not g["prefix"].endswith("/"):
        g["prefix"] += "/"
    return cfg
