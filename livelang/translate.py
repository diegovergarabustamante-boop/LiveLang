"""Translation backends (pluggable) and a persistent translation cache."""
from __future__ import annotations

import json
import logging
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable, Protocol

log = logging.getLogger(__name__)

LANGUAGES = {
    "auto": "Auto-detect",
    "ja": "Japanese",
    "en": "English",
    "es": "Spanish",
    "zh-CN": "Chinese (Simplified)",
    "zh-TW": "Chinese (Traditional)",
    "ko": "Korean",
    "fr": "French",
    "de": "German",
    "pt": "Portuguese",
    "ru": "Russian",
}


class TranslationError(Exception):
    pass


class Translator(Protocol):
    name: str

    def translate(self, text: str, source: str, target: str) -> str: ...


class GoogleFreeTranslator:
    """Google Translate's public web endpoint. Free, no key, needs internet."""

    name = "Google (free)"
    URL = "https://translate.googleapis.com/translate_a/single"

    def translate(self, text: str, source: str, target: str) -> str:
        body = urllib.parse.urlencode({"q": text}).encode()
        query = urllib.parse.urlencode({"client": "gtx", "sl": source, "tl": target, "dt": "t"})
        req = urllib.request.Request(
            f"{self.URL}?{query}",
            data=body,
            headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/x-www-form-urlencoded"},
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            return "".join(seg[0] for seg in data[0] if seg and seg[0]).strip()
        except Exception as ex:
            raise TranslationError(str(ex)) from ex

    def translate_many(self, texts: list[str], source: str, target: str) -> list[str]:
        """One request for many short texts (one per line); falls back to one request each."""
        if len(texts) > 1:
            joined = self.translate("\n".join(t.replace("\n", " ") for t in texts), source, target)
            parts = [p.strip() for p in joined.split("\n")]
            if len(parts) == len(texts):
                return parts
        return [self.translate(t, source, target) for t in texts]


class MyMemoryTranslator:
    """MyMemory public API. Free and keyless (about 5000 chars/day per IP), one request per text."""

    name = "MyMemory (free)"
    URL = "https://api.mymemory.translated.net/get"

    def translate(self, text: str, source: str, target: str) -> str:
        if source == "auto":
            raise TranslationError("MyMemory needs an explicit source language")
        query = urllib.parse.urlencode({"q": text[:480], "langpair": f"{source}|{target}"})
        req = urllib.request.Request(f"{self.URL}?{query}", headers={"User-Agent": "Mozilla/5.0"})
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except Exception as ex:
            raise TranslationError(str(ex)) from ex
        if data.get("quotaFinished") or str(data.get("responseStatus")) != "200":
            raise TranslationError(f"MyMemory: {data.get('responseDetails') or data.get('responseStatus')}")
        return str(data["responseData"]["translatedText"]).strip()


class FallbackTranslator:
    """Tries several backends in order. A backend that fails is skipped for a growing cooldown.

    This keeps real-time use alive when a free endpoint rate-limits us (HTTP 429): the next
    backend takes over immediately and the failed one is retried later. `on_event` receives
    human-readable notices ("Google (free) is rate-limited - using MyMemory") for the UI.
    """

    def __init__(self, backends: list[Translator], on_event: Callable[[str], None] | None = None):
        self.backends = backends
        self.on_event = on_event or (lambda _msg: None)
        self._lock = threading.Lock()
        self._until: dict[str, float] = {}  # backend name -> monotonic time it may be tried again
        self._fails: dict[str, int] = {}
        self._active = ""

    @property
    def name(self) -> str:
        return self._active or self.backends[0].name

    def _usable(self) -> list[Translator]:
        now = time.monotonic()
        with self._lock:
            ok = [b for b in self.backends if self._until.get(b.name, 0) <= now]
        return ok or self.backends[-1:]  # everything cooling down: still try the last resort

    def _failed(self, b: Translator, ex: Exception) -> None:
        with self._lock:
            n = self._fails[b.name] = self._fails.get(b.name, 0) + 1
            wait = min(30 * 2 ** (n - 1), 900)
            self._until[b.name] = time.monotonic() + wait
        reason = "rate-limited (HTTP 429)" if "429" in str(ex) else str(ex)[:80]
        self.on_event(f"{b.name} failed: {reason}. Pausing it for {wait}s.")

    def _succeeded(self, b: Translator) -> None:
        with self._lock:
            self._fails.pop(b.name, None)
            changed = self._active != b.name
            first = self._active == ""
            self._active = b.name
        if changed and not first:
            self.on_event(f"Now translating with {b.name}.")

    def translate_many(self, texts: list[str], source: str, target: str) -> list[str]:
        errors = []
        for b in self._usable():
            try:
                out = translate_many(b, texts, source, target)
            except TranslationError as ex:
                self._failed(b, ex)
                errors.append(f"{b.name}: {ex}")
                continue
            self._succeeded(b)
            return out
        raise TranslationError("; ".join(errors) or "no translator available")

    def translate(self, text: str, source: str, target: str) -> str:
        return self.translate_many([text], source, target)[0]


class ArgosTranslator:
    """Offline translation (Argos Translate / CTranslate2). No network, no rate limits.

    Needs `pip install argostranslate` and a one-time language-pair download
    (`install_pair`). Languages without a direct pair are routed through English.
    """

    name = "Argos (offline)"

    @staticmethod
    def available() -> bool:
        try:
            import argostranslate.translate  # noqa: F401
        except Exception:
            return False
        return True

    @staticmethod
    def has_pair(source: str, target: str) -> bool:
        try:
            import argostranslate.translate as at

            langs = {l.code: l for l in at.get_installed_languages()}
            s, t = langs.get(source.split("-")[0]), langs.get(target.split("-")[0])
            return bool(s and t and s.get_translation(t))
        except Exception:
            return False

    @staticmethod
    def install_pair(source: str, target: str) -> None:
        """Download missing models (direct pair, or via English). Blocking; run off the UI thread."""
        import argostranslate.package as ap

        ap.update_package_index()
        avail = ap.get_available_packages()
        s0, t0 = source.split("-")[0], target.split("-")[0]
        hops = [(s0, t0)] if s0 == "en" or t0 == "en" else [(s0, "en"), ("en", t0)]
        for a, b in hops:
            pkg = next((p for p in avail if p.from_code == a and p.to_code == b), None)
            if pkg is None:
                raise TranslationError(f"No offline model for {a}→{b}")
            ap.install_from_path(pkg.download())

    def translate(self, text: str, source: str, target: str) -> str:
        import argostranslate.translate as at

        s0, t0 = source.split("-")[0], target.split("-")[0]
        if s0 == "auto" or not self.has_pair(s0, t0):
            raise TranslationError(f"offline model {source}→{target} not installed")
        try:
            return at.translate(text, s0, t0).strip()
        except Exception as ex:
            raise TranslationError(str(ex)) from ex


def build_translator(on_event: Callable[[str], None] | None = None) -> FallbackTranslator:
    """Google first (best quality), MyMemory as free online backup, offline model if installed."""
    backends: list[Translator] = [GoogleFreeTranslator(), MyMemoryTranslator()]
    if ArgosTranslator.available():
        backends.append(ArgosTranslator())
    return FallbackTranslator(backends, on_event)


def translate_many(translator: Translator, texts: list[str], source: str, target: str) -> list[str]:
    if hasattr(translator, "translate_many"):
        return translator.translate_many(texts, source, target)
    return [translator.translate(t, source, target) for t in texts]


def normalize(text: str) -> str:
    return " ".join(text.split())


class TranslationCache:
    """Thread-safe cache keyed by (source, target, normalized text), persisted as JSON."""

    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        self._dirty = False
        try:
            self._data: dict[str, str] = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self._data = {}

    @staticmethod
    def _key(text: str, source: str, target: str) -> str:
        return f"{source}>{target}:{normalize(text)}"

    def get(self, text: str, source: str, target: str) -> str | None:
        with self._lock:
            return self._data.get(self._key(text, source, target))

    def put(self, text: str, source: str, target: str, translation: str) -> None:
        with self._lock:
            self._data[self._key(text, source, target)] = translation
            self._dirty = True

    def save(self) -> None:
        with self._lock:
            if not self._dirty:
                return
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self._data, ensure_ascii=False), encoding="utf-8")
            self._dirty = False
