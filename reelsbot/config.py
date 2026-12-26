import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
STATE_PATH = ROOT / "data" / "state.json"
WORK_DIR = ROOT / "work"
CONFIG_PATH = ROOT / "config.yaml"
BLANK = "ТОЛТЫРЫҢЫЗ"
FONTS_DIR = ROOT / "assets" / "fonts"


def load_config() -> dict:
    config = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    left = unfilled(config)
    if left:
        raise SystemExit("config.yaml is not filled in yet: " + ", ".join(left))
    return config


def unfilled(value, path: str = "") -> list[str]:
    """Where the example text of the template still stands."""
    if isinstance(value, dict):
        return [p for k, v in value.items()
                for p in ([f"{path}{k}"] if BLANK in str(k) else []) + unfilled(v, f"{path}{k}.")]
    if isinstance(value, list):
        return [p for v in value for p in unfilled(v, path)]
    return [path.rstrip(".")] if BLANK in str(value) else []


def secret(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"{name} is not set. Add it to GitHub Secrets.")
    return value


def chat_ref(value: str) -> int | str:
    """A channel is given as a numeric id (-100...) or as @username."""
    value = value.strip()
    return int(value) if value.lstrip("-").isdigit() else value
