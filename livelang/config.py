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


PREVIEW_FPS = (15, 30, 60)
PREVIEW_QUALITY = ("fast", "balanced", "high")
PREVIEW_SHARPEN = {"off": 0.0, "low": 0.4, "medium": 0.7, "high": 1.1}  # level -> unsharp-mask amount


@dataclass
class DetectionTiming:
    """When LiveLang reads the screen. Defaults are the values tuned on real gameplay."""
    story_settle_ms: int = 550  # dialogue box must stay unchanged this long (typewriter pauses at punctuation)
    story_threshold_pct: float = 0.4  # % of pixels that must change to count as "changed"
    battle_settle_ms: int = 150  # full screen must stay still this long
    battle_threshold_pct: float = 1.0
    battle_max_wait_ms: int = 1000  # battle scenes never stand still: force a read at least this often

    # field -> (min, max); loading clamps to these so a hand-edited file can't break the detector
    LIMITS = {
        "story_settle_ms": (100, 3000),
        "story_threshold_pct": (0.05, 5.0),
        "battle_settle_ms": (50, 2000),
        "battle_threshold_pct": (0.1, 10.0),
        "battle_max_wait_ms": (300, 5000),
    }

    @classmethod
    def from_dict(cls, data: dict) -> "DetectionTiming":
        default = cls()
        values = {}
        for name, (lo, hi) in cls.LIMITS.items():
            try:
                v = float(data.get(name, getattr(default, name)))
            except (TypeError, ValueError):
                v = float(getattr(default, name))
            v = min(hi, max(lo, v))
            values[name] = type(getattr(default, name))(round(v, 2) if isinstance(getattr(default, name), float) else round(v))
        return cls(**values)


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
    chat_show_original: bool = True  # show the source text under each translation in the chat
    timing: DetectionTiming = field(default_factory=DetectionTiming)
    preview_fps: int = 30  # 15 | 30 | 60: capture + preview rate (can't exceed the game's own frame rate)
    preview_quality: str = "high"  # fast | balanced | high: how the frame is scaled into the preview
    preview_sharpen: str = "medium"  # off | low | medium | high: sharpening after the "high" downscale
    window_geometry: str = ""  # Qt saveGeometry() as base64: size, position, maximized/full screen
    splitter_state: str = ""  # Qt QSplitter.saveState() as base64: game preview vs chat width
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
        timing = DetectionTiming.from_dict(data.pop("timing", None) or {})
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        if known.get("preview_fps") not in PREVIEW_FPS:
            known.pop("preview_fps", None)
        if known.get("preview_quality") not in PREVIEW_QUALITY:
            known.pop("preview_quality", None)
        if known.get("preview_sharpen") not in PREVIEW_SHARPEN:
            known.pop("preview_sharpen", None)
        return cls(**known, profiles=profiles, timing=timing)

    def save(self) -> None:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        SETTINGS_PATH.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")
