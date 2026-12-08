"""Translation backends (pluggable) and a persistent translation cache."""
from __future__ import annotations

import json
import threading
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Protocol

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
