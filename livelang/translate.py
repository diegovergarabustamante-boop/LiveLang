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


class UnsupportedPair(TranslationError):
    """The backend can't handle this request at all (not a failure: no cooldown, just skip it)."""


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

    def __init__(
        self,
        backends: list[Translator],
        on_event: Callable[[str], None] | None = None,
        offline: Translator | None = None,
        prefer_offline: Callable[[], bool] = lambda: False,
    ):
        self._online = backends
        self._offline = offline
        self._prefer_offline = prefer_offline
        self.on_event = on_event or (lambda _msg: None)
        self._lock = threading.Lock()
        self._until: dict[str, float] = {}  # backend name -> monotonic time it may be tried again
        self._fails: dict[str, int] = {}
        self._active = ""

    @property
    def backends(self) -> list[Translator]:
        if self._offline is None:
            return list(self._online)
        return [self._offline, *self._online] if self._prefer_offline() else [*self._online, self._offline]

    @property
    def name(self) -> str:
        return self._active or self.backends[0].name

    def _usable(self) -> list[Translator]:
        now = time.monotonic()
        backends = self.backends
        with self._lock:
            ok = [b for b in backends if self._until.get(b.name, 0) <= now]
        return ok or backends[-1:]  # everything cooling down: still try the last resort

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
        unsupported = []
        for b in self._usable():
            try:
                out = translate_many(b, texts, source, target)
            except UnsupportedPair as ex:
                unsupported.append(str(ex))
                continue
            except TranslationError as ex:
                self._failed(b, ex)
                errors.append(f"{b.name}: {_short_reason(ex)}")
                continue
            self._succeeded(b)
            return out
        parts = errors + [f"offline: {u}" for u in unsupported]
        raise TranslationError("; ".join(parts) or "no translator available")

    def translate(self, text: str, source: str, target: str) -> str:
        return self.translate_many([text], source, target)[0]


def _short_reason(ex: Exception) -> str:
    """One readable phrase per failed service (the chat shows them for every failed line)."""
    msg = str(ex)
    if "429" in msg or "Too Many Requests" in msg:
        return "blocking us for now (too many requests)"
    if "explicit source language" in msg:
        return "needs a source language (not Auto-detect)"
    return msg[:80]


def build_translator(
    on_event: Callable[[str], None] | None = None,
    get_offline_model: Callable[[], str] = lambda: "",
    prefer_offline: Callable[[], bool] = lambda: False,
    get_offline_device: Callable[[str], str] = lambda _id: "cpu",
) -> FallbackTranslator:
    """Online: Google first (best quality), MyMemory as backup. The offline model (chosen in the
    Translation models dialog) is the last resort, or the first choice when `prefer_offline()`."""
    from .models import OfflineTranslator

    chain: list[Translator] = [GoogleFreeTranslator(), MyMemoryTranslator()]
    offline = OfflineTranslator(get_offline_model, get_offline_device)
    return FallbackTranslator(chain, on_event, offline=offline, prefer_offline=prefer_offline)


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
