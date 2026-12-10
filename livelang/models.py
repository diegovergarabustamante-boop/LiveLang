"""Catalog, download and runtime of optional OFFLINE translation models (CTranslate2).

Offline models need no internet and have no rate limits, which is what real-time use wants.
They are downloaded on demand (a few hundred MB) into %APPDATA%/LiveLang/models/<id>/.
Add a model by adding a `ModelSpec` to CATALOG; the UI is generated from it (one dialog page per
source language, `ModelSpec.page`; many-language models go to the "Multilingual" page).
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

# M2M100 uses plain ISO codes wrapped as "__xx__" tokens.
M2M_CODES = {
    "ja": "ja", "en": "en", "es": "es", "zh-CN": "zh", "zh-TW": "zh",
    "ko": "ko", "fr": "fr", "de": "de", "pt": "pt", "ru": "ru",
}

MADLAD_CODES = {
    "ja": "ja", "en": "en", "es": "es", "zh-CN": "zh", "zh-TW": "zh_Hant",
    "ko": "ko", "fr": "fr", "de": "de", "pt": "pt", "ru": "ru",
}


@dataclass(frozen=True)
class ModelSpec:
    id: str
    name: str
    family: str  # "marian" | "sugoi" (one language pair) | "nllb" | "madlad" | "m2m100" (many languages)
    repo: str  # Hugging Face repo with the CTranslate2-converted files
    files: tuple[str, ...]
    size_mb: int
    pairs: tuple[tuple[str, str], ...] | None  # supported (src, dst); None = any pair in NLLB_CODES
    license: str
    summary: str  # what it is for
    pros: tuple[str, ...] = field(default_factory=tuple)
    cons: tuple[str, ...] = field(default_factory=tuple)
    extra: tuple[tuple[str, str], ...] = ()  # (repo, file) pairs fetched from other repos
    min_ram_gb: int = 0  # shown as a warning for heavy models
    recommended: bool = False  # highlighted in its page

    @property
    def page(self) -> str:
        """Page (tab) of the models dialog: the source language, or "multi" for many-language models."""
        if self.pairs is None:
            return "multi"
        src = self.pairs[0][0]
        return "zh" if src.startswith("zh") else src

    def supports(self, src: str, dst: str) -> bool:
        if self.pairs is not None:
            return (src, dst) in self.pairs
        return src in NLLB_CODES and dst in NLLB_CODES and src != dst  # same set for MADLAD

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
        summary="Small, fast model for one language pair: Chinese (simplified or traditional) → English.",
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
        summary="Small, fast model for Korean → English. The Big model below is clearly better if you can "
        "spare ~850 MB.",
        pros=("Small and fast", "Free license", "Works offline"),
        cons=("Only Korean → English", "Literal, limited context"),
    ),
    ModelSpec(
        id="opus-big-ko-en",
        name="OPUS-MT Big Korean → English",
        family="marian",
        repo="eskara1398/opus-mt-tc-big-ko-en-ct2",  # ooeoeo's float16 conversion outputs only "⁇"
        files=("model.bin", "config.json", "source_vocabulary.json", "target_vocabulary.json", "source.spm", "target.spm"),
        size_mb=845,
        pairs=(("ko", "en"),),
        license="Apache-2.0 (free for any use)",
        summary="The larger \"transformer-big\" OPUS-MT model for Korean → English. Natural, accurate lines "
        "and UI labels; the best Korean → English choice here.",
        pros=("Much better than the small Korean model and M2M100", "Still fast on CPU (~17 ms per line measured)", "Free license"),
        cons=("Only Korean → English", "~850 MB download"),
        recommended=True,
    ),
    ModelSpec(
        id="opus-ko-es",
        name="OPUS-MT Korean → Spanish",
        family="marian",
        repo="manancode/opus-mt-ko-es-ctranslate2-android",
        files=_MARIAN_FILES,
        size_mb=83,
        pairs=(("ko", "es"),),
        license="Apache-2.0 (free for any use)",
        summary="Tiny direct Korean → Spanish model. Surprisingly good on everyday dialogue and menu text "
        "for its size; the quickest way to read Korean games in Spanish.",
        pros=("Tiny download, instant on CPU (~12 ms per line measured)", "Direct Korean → Spanish, no English in between", "Free license"),
        cons=("Only Korean → Spanish", "Small model: can miss game jargon (e.g. \"skill\")"),
        recommended=True,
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
    ModelSpec(
        id="sugoi-v4-ja-en",
        name="Sugoi v4 Japanese → English",
        family="sugoi",
        repo="entai2965/sugoi-v4-ja-en-ctranslate2",
        files=(
            "model.bin", "config.json", "source_vocabulary.json", "target_vocabulary.json",
            "spm/spm.ja.nopretok.model", "spm/spm.en.nopretok.model",
        ),
        size_mb=1110,
        pairs=(("ja", "en"),),
        license="Custom NTT license (not open source; check its terms before any commercial use)",
        summary="Community model trained for Japanese games, visual novels and manga. The best Japanese → "
        "English quality you can run offline here; a big step up from OPUS-MT on dialogue.",
        pros=("Built for game/VN dialogue and slang", "Noticeably more natural than OPUS-MT", "Reasonable size (~1.1 GB)"),
        cons=("Only Japanese → English", "Slower than OPUS-MT on CPU", "Restrictive custom license"),
        min_ram_gb=4,
        recommended=True,
    ),
    ModelSpec(
        id="m2m100-418m",
        name="M2M100 418M",
        family="m2m100",
        repo="jncraton/m2m100_418M-ct2-int8",
        files=("model.bin", "config.json", "shared_vocabulary.json", "sentencepiece.bpe.model"),
        size_mb=495,
        pairs=None,
        license="MIT (free for any use)",
        summary="Facebook's many-to-many model: translates directly between any two of the app's languages "
        "(e.g. Korean → Spanish, Japanese → Spanish). Free license, light enough for real time.",
        pros=("Direct between all the app's languages", "Free license (MIT), unlike NLLB", "Small for a multilingual model"),
        cons=("Less accurate than NLLB 1.3B or MADLAD", "Literal with slang and game jargon"),
    ),
    ModelSpec(
        id="m2m100-1.2b",
        name="M2M100 1.2B",
        family="m2m100",
        repo="jncraton/m2m100_1.2B-ct2-int8",
        files=("model.bin", "config.json", "shared_vocabulary.json", "sentencepiece.bpe.model"),
        size_mb=1255,
        pairs=None,
        license="MIT (free for any use)",
        summary="The bigger M2M100: same languages, better sentences. A free-license middle ground between "
        "M2M100 418M and MADLAD-400 3B, good for Korean → Spanish dialogue.",
        pros=("Better than M2M100 418M", "Free license (MIT)", "Direct between all the app's languages"),
        cons=("~1.3 GB download", "Slower: fine for dialogue, heavy for busy battle screens on CPU"),
        min_ram_gb=4,
    ),
    ModelSpec(
        id="nllb-1.3b",
        name="NLLB-200 (distilled 1.3B)",
        family="nllb",
        repo="JustFrederik/nllb-200-distilled-1.3B-ct2-int8",
        files=("model.bin", "config.json", "shared_vocabulary.txt", "sentencepiece.bpe.model"),
        size_mb=1400,
        pairs=None,
        license="CC-BY-NC-4.0 (NON-commercial use only)",
        summary="The bigger sibling of NLLB 600M: same languages, better accuracy. Choose it for "
        "Japanese → Spanish (or other non-English targets) when quality matters more than speed.",
        pros=("Better than NLLB 600M, direct between many languages", "Works offline"),
        cons=("~2× slower than NLLB 600M", "Non-commercial license", "Too slow for busy battle screens on CPU"),
        min_ram_gb=4,
    ),
    ModelSpec(
        id="madlad-3b",
        name="MADLAD-400 3B",
        family="madlad",
        repo="Nextcloud-AI/madlad400-3b-mt-ct2-int8",
        files=("model.bin", "config.json", "shared_vocabulary.json", "spiece.model"),
        size_mb=2950,
        pairs=None,
        license="Apache-2.0 (free for any use)",
        summary="Google's large multilingual model (400+ languages). Often the most fluent offline option "
        "for non-English targets, with a free license.",
        pros=("High quality, direct between many languages", "Free license (Apache-2.0)", "Works offline"),
        cons=("~3 GB download and RAM", "Slow on CPU: use it for dialogue/snapshots, not constant battle OCR"),
        min_ram_gb=8,
    ),
    ModelSpec(
        id="nllb-3.3b",
        name="NLLB-200 (3.3B)",
        family="nllb",
        repo="OpenNMT/nllb-200-3.3B-ct2-int8",
        files=("model.bin", "config.json", "shared_vocabulary.json"),
        extra=(("JustFrederik/nllb-200-distilled-600M-ct2-int8", "sentencepiece.bpe.model"),),
        size_mb=3360,
        pairs=None,
        license="CC-BY-NC-4.0 (NON-commercial use only)",
        summary="The largest NLLB. Highest accuracy of the NLLB family, only worth it on a strong PC.",
        pros=("Best NLLB quality", "Works offline"),
        cons=("~3.4 GB download, needs ~8 GB RAM", "Several seconds per line on CPU", "Non-commercial license"),
        min_ram_gb=8,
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
        sources = [(spec.repo, n) for n in spec.files] + list(spec.extra)
        for repo, name in sources:
            url = f"https://huggingface.co/{repo}/resolve/main/{name}"
            (target / name).parent.mkdir(parents=True, exist_ok=True)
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


_SAMPLES = {
    "ja": ["残り2体", "スキル使用", "このイベントをスキップしますか？", "あ、はい。……壁に手をつけて、どうするのですか？",
           "ヤガ市民……唯一の希望は、あの方が起きないことを祈るだけだ。", "殺戮猟兵め、殺戮猟兵の狗どもめ！",
           "選定の剣 EX Lv.10 味方単体のArtsカード性能をアップ", "夜とはいえ、賑わいはある。"],
    "zh-CN": ["剩余2个", "使用技能", "要跳过这个事件吗？", "啊，是的……把手放在墙上，要做什么呢？",
              "夜晚虽然已经降临，但这里依然热闹。", "我们唯一的希望，就是祈祷那个人不要醒来。", "确定", "取消"],
    "ko": ["남은 적 2체", "스킬 사용", "이 이벤트를 건너뛰시겠습니까?", "아, 네. ……벽에 손을 대고 뭘 하는 거죠?",
           "밤인데도 활기가 넘치는군요.", "우리의 유일한 희망은 그분이 깨어나지 않기를 비는 것뿐입니다.", "확인", "취소"],
}


def _device_compute(device: str, spec: ModelSpec) -> str:
    return "int8_float16" if device == "cuda" else "int8"


class OfflineTranslator:
    """Runs the installed CTranslate2 model chosen in the settings, on the CPU or an NVIDIA GPU."""

    name = "Offline model"

    def __init__(self, get_model_id: Callable[[], str], get_device: Callable[[str], str] = lambda _id: "cpu"):
        self._get_model_id = get_model_id
        self._get_device = get_device  # model id -> "cpu" | "cuda" (chosen by tune_device)
        self._lock = threading.Lock()
        self._loaded: tuple[str, str, object, object, object] | None = None  # id, device, translator, sp_src, sp_tgt

    def _spec(self, src: str, dst: str) -> ModelSpec:
        spec = spec_by_id(self._get_model_id())
        if spec is None or not is_installed(spec):
            raise UnsupportedPair("no offline model installed")
        if not spec.supports(src, dst):
            raise UnsupportedPair(f"{spec.name} does not support {src} → {dst}")
        self.name = spec.name + " (offline)"
        return spec

    @staticmethod
    def build(spec: ModelSpec, device: str):
        """Create (translator, sp_src, sp_tgt). On CUDA the kernels are warmed up first: the first
        few GPU calls are an order of magnitude slower than steady state."""
        import ctranslate2
        import sentencepiece as spm

        if device == "cuda":
            from . import cuda

            cuda.activate()
        d = model_dir(spec)
        tr = ctranslate2.Translator(
            str(d), device=device, compute_type=_device_compute(device, spec), inter_threads=1, intra_threads=4
        )
        if spec.family == "marian":
            sp_src, sp_tgt = spm.SentencePieceProcessor(str(d / "source.spm")), spm.SentencePieceProcessor(str(d / "target.spm"))
        elif spec.family == "sugoi":
            sp_src = spm.SentencePieceProcessor(str(d / "spm/spm.ja.nopretok.model"))
            sp_tgt = spm.SentencePieceProcessor(str(d / "spm/spm.en.nopretok.model"))
        elif spec.family == "madlad":
            sp_src = sp_tgt = spm.SentencePieceProcessor(str(d / "spiece.model"))
        else:
            sp_src = sp_tgt = spm.SentencePieceProcessor(str(d / "sentencepiece.bpe.model"))
        parts = (tr, sp_src, sp_tgt)
        if device == "cuda":
            src, dst = (spec.pairs[0] if spec.pairs else ("ja", "en"))
            for _ in range(6):
                OfflineTranslator.run(spec, parts, _SAMPLES.get(src, _SAMPLES["ja"]), src, dst)
        return parts

    def _load(self, spec: ModelSpec):
        device = self._get_device(spec.id)
        with self._lock:
            if self._loaded and self._loaded[:2] == (spec.id, device):
                return self._loaded[2:]
            try:
                parts = self.build(spec, device)
            except Exception:
                if device == "cpu":
                    raise
                device, parts = "cpu", self.build(spec, "cpu")  # GPU broke (driver, VRAM...): stay usable
            self._loaded = (spec.id, device, *parts)
            return parts

    @staticmethod
    def run(spec: ModelSpec, parts, texts: list[str], source: str, target: str) -> list[str]:
        tr, sp_src, sp_tgt = parts
        if spec.family == "marian":
            batch = [sp_src.encode(t, out_type=str) + ["</s>"] for t in texts]
            res = tr.translate_batch(
                batch, beam_size=4, max_decoding_length=max(32, 4 * max(map(len, batch))), repetition_penalty=1.1
            )
            return [sp_tgt.decode(r.hypotheses[0]).strip() for r in res]
        if spec.family == "sugoi":
            batch = [sp_src.encode(t, out_type=str) for t in texts]
            res = tr.translate_batch(batch, beam_size=5, max_decoding_length=max(32, 4 * max(map(len, batch))))
            return [sp_tgt.decode(r.hypotheses[0]).replace("<unk>", "").strip() for r in res]
        if spec.family == "madlad":
            tag = f"<2{MADLAD_CODES[target]}>"
            batch = [sp_src.encode(f"{tag} {t}", out_type=str) + ["</s>"] for t in texts]
            res = tr.translate_batch(
                batch, beam_size=4, max_decoding_length=max(32, 4 * max(map(len, batch))), repetition_penalty=1.1
            )
            return [sp_tgt.decode(r.hypotheses[0]).strip() for r in res]
        if spec.family == "m2m100":
            src_code, dst_code = f"__{M2M_CODES[source]}__", f"__{M2M_CODES[target]}__"
        else:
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

    def translate_many(self, texts: list[str], source: str, target: str) -> list[str]:
        spec = self._spec(source, target)
        try:
            return self.run(spec, self._load(spec), texts, source, target)
        except UnsupportedPair:
            raise
        except Exception as ex:
            raise TranslationError(f"offline model error: {ex}") from ex

    def translate(self, text: str, source: str, target: str) -> str:
        return self.translate_many([text], source, target)[0]


def tune_device(spec: ModelSpec) -> tuple[str, dict[str, float]]:
    """Benchmark CPU vs GPU for this model on game-like lines (batch of 8, warmed up).

    Returns (best device, {device: ms per line}). The GPU is only chosen if it is clearly
    faster: for big models it often is not, and it uses VRAM the OCR may need.
    """
    import time

    src, dst = spec.pairs[0] if spec.pairs else ("ja", "en")
    texts = _SAMPLES.get(src, _SAMPLES["ja"])
    from . import cuda

    devices = ["cpu"] + (["cuda"] if cuda.status().ready else [])
    timings: dict[str, float] = {}
    for dev in devices:
        try:
            parts = OfflineTranslator.build(spec, dev)
            OfflineTranslator.run(spec, parts, texts, src, dst)
            t = time.perf_counter()
            for _ in range(3):
                OfflineTranslator.run(spec, parts, texts, src, dst)
            timings[dev] = (time.perf_counter() - t) / (3 * len(texts)) * 1000
        except Exception:
            continue
        finally:
            parts = None
    best = "cpu"
    if "cuda" in timings and timings["cuda"] < timings.get("cpu", float("inf")) * 0.8:
        best = "cuda"
    return best, timings
