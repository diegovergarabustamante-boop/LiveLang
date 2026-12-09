"""Persistent settings stored as JSON under %APPDATA%/LiveLang."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

APP_DIR = Path(os.environ.get("APPDATA", Path.home())) / "LiveLang"
SETTINGS_PATH = APP_DIR / "settings.json"
CACHE_PATH = APP_DIR / "translation_cache.json"

# A region is stored normalized to the captured frame: (x, y, w, h) in 0..1,
# so it survives window resizes.
Region = tuple[float, float, float, float]


@dataclass
class Profile:
    """Per-target-window settings (matched by window title)."""
    story_region: Region | None = None
    battle_region: Region | None = None
    # Regexes for app-specific UI text that should never be translated (searched per OCR line).
    ignore_patterns: list[str] = field(default_factory=list)


@dataclass
class Settings:
    source_lang: str = "ja"
    target_lang: str = "en"
    mode: str = "story"  # story | battle
    snapshot_hotkey: str = "F9"
    offline_model: str = ""  # id of the installed offline translation model to use ("" = none)
    offline_device: dict[str, str] = field(default_factory=dict)  # model id -> "cpu" | "cuda" (benchmark result)
    offline_timings: dict[str, dict[str, float]] = field(default_factory=dict)  # model id -> {device: ms/line}
    prefer_offline: bool = False  # try the offline model before the online services
    reading_order_numbers: bool = True  # number boxes top→bottom, then left→right
    use_cuda: bool = True  # allow the NVIDIA GPU (CUDA) for offline translation; off = always the CPU
    last_window_title: str = ""
    ocr_provider: str = ""  # cached benchmark winner, "" = not decided yet
    ocr_provider_key: str = ""  # adapter/runtime fingerprint the choice was made for
    profiles: dict[str, Profile] = field(default_factory=dict)

    def profile(self, window_title: str) -> Profile:
        return self.profiles.setdefault(window_title, Profile())

    @classmethod
    def load(cls) -> "Settings":
        try:
            data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        profiles = {
            k: Profile(**{f: (v if f == "ignore_patterns" else (tuple(v) if v else None)) for f, v in p.items()})
            for k, p in data.pop("profiles", {}).items()
        }
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**known, profiles=profiles)

    def save(self) -> None:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        SETTINGS_PATH.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")
