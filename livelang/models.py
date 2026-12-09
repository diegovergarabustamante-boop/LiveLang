"""Catalog, download and runtime of optional OFFLINE translation models (CTranslate2).

Offline models need no internet and have no rate limits, which is what real-time use wants.
They are downloaded on demand (a few hundred MB) into %APPDATA%/LiveLang/models/<id>/.
Add a model by adding a `ModelSpec` to CATALOG; the UI is generated from it.
"""
from __future__ import annotations

import shutil
import threading
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .config import APP_DIR
from .translate import TranslationError, UnsupportedPair

MODELS_DIR = APP_DIR / "models"

# NLLB language codes for the app's language list.
NLLB_CODES = {
    "ja": "jpn_Jpan", "en": "eng_Latn", "es": "spa_Latn", "zh-CN": "zho_Hans", "zh-TW": "zho_Hant",
    "ko": "kor_Hang", "fr": "fra_Latn", "de": "deu_Latn", "pt": "por_Latn", "ru": "rus_Cyrl",
}


@dataclass(frozen=True)
class ModelSpec:
    id: str
    name: str
    family: str  # "marian" (one language pair) | "nllb" (many languages)
    repo: str  # Hugging Face repo with the CTranslate2-converted files
    files: tuple[str, ...]
    size_mb: int
    pairs: tuple[tuple[str, str], ...] | None  # supported (src, dst); None = any pair in NLLB_CODES
    license: str
    summary: str  # what it is for
    pros: tuple[str, ...] = field(default_factory=tuple)
    cons: tuple[str, ...] = field(default_factory=tuple)

    def supports(self, src: str, dst: str) -> bool:
        if self.pairs is not None:
            return (src, dst) in self.pairs
        return src in NLLB_CODES and dst in NLLB_CODES and src != dst

    @property
    def languages(self) -> str:
        if self.pairs is None:
            return "any of the app's languages (ja, en, es, zh, ko, fr, de, pt, ru)"
        return ", ".join(f"{a} → {b}" for a, b in self.pairs)


_MARIAN_FILES = ("model.bin", "config.json", "shared_vocabulary.json", "source.spm", "target.spm")

CATALOG: tuple[ModelSpec, ...] = (
    ModelSpec(
        id="opus-ja-en",
        name="OPUS-MT Japanese → English",
        family="marian",
        repo="gaudi/opus-mt-ja-en-ctranslate2",
        files=_MARIAN_FILES,
        size_mb=155,
        pairs=(("ja", "en"),),
        license="Apache-2.0 (free for any use)",
        summary="Small, fast model for one language pair. Best choice for real-time Japanese → English on any PC.",
        pros=("Small download, very fast even on CPU (~20 ms per line measured)", "Free license", "Never rate-limited, works offline"),
        cons=("Only Japanese → English", "Literal: weak with names, slang and context", "Short UI labels can come out odd"),
    ),
    ModelSpec(
        id="opus-zh-en",
        name="OPUS-MT Chinese → English",
        family="marian",
        repo="gaudi/opus-mt-zh-en-ctranslate2",
        files=_MARIAN_FILES,
        size_mb=156,
        pairs=(("zh-CN", "en"), ("zh-TW", "en")),
        license="Apache-2.0 (free for any use)",
        summary="Same idea as the Japanese model, for Chinese → English.",
        pros=("Small and fast", "Free license", "Works offline"),
        cons=("Only Chinese → English", "Literal, limited context"),
    ),
    ModelSpec(
        id="opus-ko-en",
        name="OPUS-MT Korean → English",
        family="marian",
        repo="gaudi/opus-mt-ko-en-ctranslate2",
        files=_MARIAN_FILES,
        size_mb=156,
        pairs=(("ko", "en"),),
        license="Apache-2.0 (free for any use)",
        summary="Same idea as the Japanese model, for Korean → English.",
        pros=("Small and fast", "Free license", "Works offline"),
        cons=("Only Korean → English", "Literal, limited context"),
    ),
    ModelSpec(
        id="nllb-600m",
        name="NLLB-200 (distilled 600M)",
        family="nllb",
        repo="JustFrederik/nllb-200-distilled-600M-ct2-int8",
        files=("model.bin", "config.json", "shared_vocabulary.txt", "sentencepiece.bpe.model"),
        size_mb=650,
        pairs=None,
        license="CC-BY-NC-4.0 (NON-commercial use only)",
        summary="One big multilingual model: translates directly between most of the app's languages, "
        "e.g. Japanese → Spanish without going through English.",
        pros=("Many languages in one download", "Direct Japanese → Spanish", "Works offline"),
        cons=("~4× bigger and ~6× slower than OPUS-MT on CPU (~130 ms per line measured; fine for dialogue, heavy for busy battle screens)", "Non-commercial license", "Still literal with game jargon"),
    ),
)


def spec_by_id(model_id: str) -> ModelSpec | None:
    return next((m for m in CATALOG if m.id == model_id), None)


def model_dir(spec: ModelSpec) -> Path:
    return MODELS_DIR / spec.id


def is_installed(spec: ModelSpec) -> bool:
    return (model_dir(spec) / ".complete").exists()


def delete(spec: ModelSpec) -> None:
    shutil.rmtree(model_dir(spec), ignore_errors=True)


def download(spec: ModelSpec, progress: Callable[[float], None], cancel: threading.Event) -> None:
    """Blocking download of all files (progress 0..1). Raises TranslationError on failure/cancel."""
    target = model_dir(spec)
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True, exist_ok=True)
    total = spec.size_mb * 1_000_000
    done = 0
    try:
        for name in spec.files:
            url = f"https://huggingface.co/{spec.repo}/resolve/main/{name}"
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "LiveLang"}), timeout=30) as r:
                with open(target / name, "wb") as f:
                    while chunk := r.read(1 << 20):
                        if cancel.is_set():
                            raise TranslationError("Download cancelled")
                        f.write(chunk)
                        done += len(chunk)
                        progress(min(1.0, done / total))
        (target / ".complete").write_text("ok")
    except TranslationError:
        shutil.rmtree(target, ignore_errors=True)
        raise
    except Exception as ex:
        shutil.rmtree(target, ignore_errors=True)
        raise TranslationError(f"Download failed: {ex}") from ex


class OfflineTranslator:
    """Runs the installed CTranslate2 model chosen in the settings (CPU, int8)."""

    name = "Offline model"

    def __init__(self, get_model_id: Callable[[], str]):
        self._get_model_id = get_model_id
        self._lock = threading.Lock()
        self._loaded: tuple[str, object, object, object] | None = None  # id, translator, sp_src, sp_tgt

    def _spec(self, src: str, dst: str) -> ModelSpec:
        spec = spec_by_id(self._get_model_id())
        if spec is None or not is_installed(spec):
            raise UnsupportedPair("no offline model installed")
        if not spec.supports(src, dst):
            raise UnsupportedPair(f"{spec.name} does not support {src} → {dst}")
        self.name = spec.name + " (offline)"
        return spec

    def _load(self, spec: ModelSpec):
        with self._lock:
            if self._loaded and self._loaded[0] == spec.id:
                return self._loaded[1:]
            import ctranslate2
            import sentencepiece as spm

            d = model_dir(spec)
            tr = ctranslate2.Translator(str(d), device="cpu", compute_type="int8", inter_threads=1, intra_threads=4)
            if spec.family == "marian":
                sp_src, sp_tgt = spm.SentencePieceProcessor(str(d / "source.spm")), spm.SentencePieceProcessor(str(d / "target.spm"))
            else:
                sp_src = sp_tgt = spm.SentencePieceProcessor(str(d / "sentencepiece.bpe.model"))
            self._loaded = (spec.id, tr, sp_src, sp_tgt)
            return tr, sp_src, sp_tgt

    def translate_many(self, texts: list[str], source: str, target: str) -> list[str]:
        spec = self._spec(source, target)
        try:
            tr, sp_src, sp_tgt = self._load(spec)
            if spec.family == "marian":
                batch = [sp_src.encode(t, out_type=str) + ["</s>"] for t in texts]
                res = tr.translate_batch(
                    batch, beam_size=4, max_decoding_length=max(32, 4 * max(map(len, batch))), repetition_penalty=1.1
                )
                return [sp_tgt.decode(r.hypotheses[0]).strip() for r in res]
            src_code, dst_code = NLLB_CODES[source], NLLB_CODES[target]
            batch = [[src_code] + sp_src.encode(t, out_type=str) + ["</s>"] for t in texts]
            res = tr.translate_batch(
                batch,
                target_prefix=[[dst_code]] * len(texts),
                beam_size=4,
                max_decoding_length=max(32, 4 * max(map(len, batch))),
                repetition_penalty=1.1,
            )
            return [sp_tgt.decode(r.hypotheses[0][1:]).strip() for r in res]
        except UnsupportedPair:
            raise
        except Exception as ex:
            raise TranslationError(f"offline model error: {ex}") from ex

    def translate(self, text: str, source: str, target: str) -> str:
        return self.translate_many([text], source, target)[0]
