"""Catalog, download and runtime of optional OFFLINE translation models (CTranslate2).

Offline models need no internet and have no rate limits, which is what real-time use wants.
They are downloaded on demand (a few hundred MB) into %APPDATA%/LiveLang/models/<id>/.
Add a model by adding a `ModelSpec` to CATALOG; the UI is generated from it (one dialog page per
source language, `ModelSpec.page`; many-language models go to the "Multilingual" page).
"""
from __future__ import annotations

import json
import re
import shutil
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .config import APP_DIR
from .translate import TranslationError, UnsupportedPair

MODELS_DIR = APP_DIR / "models"
CUSTOM_PATH = APP_DIR / "custom_models.json"  # models the user added (Hugging Face repo or local folder)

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
    custom: bool = False  # added by the user (stored in custom_models.json)
    local_path: str = ""  # custom model in a folder on this PC: used in place, never downloaded or deleted

    @property
    def page(self) -> str:
        """Page (tab) of the models dialog: the source language, "multi" for many-language models,
        or "custom" for the ones the user added."""
        if self.custom:
            return "custom"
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
    return next((m for m in all_specs() if m.id == model_id), None)


def all_specs() -> list[ModelSpec]:
    """The built-in catalog plus the models the user added."""
    return [*CATALOG, *custom_specs()]


def model_dir(spec: ModelSpec) -> Path:
    return Path(spec.local_path) if spec.local_path else MODELS_DIR / spec.id


def is_installed(spec: ModelSpec) -> bool:
    if spec.local_path:
        return (model_dir(spec) / "model.bin").exists()
    return (model_dir(spec) / ".complete").exists()


def delete(spec: ModelSpec) -> None:
    if not spec.local_path:  # never delete the user's own folder
        shutil.rmtree(model_dir(spec), ignore_errors=True)


# ------------------------------------------------------------------ custom (user-added) models

# Model types a custom model can be. Pair families translate one language pair, the rest any pair.
FAMILIES = {
    "marian": "OPUS-MT / Marian — one language pair",
    "nllb": "NLLB-200 — many languages",
    "m2m100": "M2M100 — many languages",
    "madlad": "MADLAD-400 — many languages",
    "sugoi": "Sugoi — Japanese → English",
}
PAIR_FAMILIES = {"marian", "sugoi"}
# Tokenizer files each family needs, besides model.bin + config.json + vocabulary.
_FAMILY_FILES = {
    "marian": ("source.spm", "target.spm"),
    "sugoi": ("spm/spm.ja.nopretok.model", "spm/spm.en.nopretok.model"),
    "madlad": ("spiece.model",),
    "nllb": ("sentencepiece.bpe.model",),
    "m2m100": ("sentencepiece.bpe.model",),
}
_NLLB_SPM = ("JustFrederik/nllb-200-distilled-600M-ct2-int8", "sentencepiece.bpe.model")  # same for every NLLB
# OPUS-MT names use 2- or 3-letter codes: map them to the app's language codes.
_OPUS_CODES = {
    "ja": "ja", "jap": "ja", "jpn": "ja", "en": "en", "eng": "en", "es": "es", "spa": "es", "zh": "zh-CN",
    "zho": "zh-CN", "ko": "ko", "kor": "ko", "fr": "fr", "fra": "fr", "de": "de", "deu": "de", "pt": "pt",
    "por": "pt", "ru": "ru", "rus": "ru",
}
_custom_cache: list[ModelSpec] | None = None


@dataclass
class Inspection:
    """What `inspect_source` found: enough to fill the "Add a model" form."""
    source: str  # Hugging Face repo id ("owner/name") or a local folder
    local: bool
    files: dict[str, int]  # path -> size in bytes
    family: str  # best guess, the user can change it
    pair: tuple[str, str] | None  # guessed from the name for pair families
    name: str

    def files_for(self, family: str) -> tuple[str, ...]:
        """The files to download for this family (only what the runtime needs, not PyTorch weights)."""
        keep = ["model.bin", "config.json"]
        keep += [f for f in self.files if "/" not in f and re.search(r"vocabulary\.(json|txt)$", f)]
        keep += [f for f in _FAMILY_FILES[family] if f in self.files]
        return tuple(dict.fromkeys(keep))

    def missing_for(self, family: str) -> list[str]:
        """Required files the source lacks (NLLB's tokenizer is fetched from another repo, so it never lacks)."""
        need = ["model.bin", "config.json", *_FAMILY_FILES[family]]
        if family == "nllb":
            need.remove("sentencepiece.bpe.model")
        missing = [f for f in need if f not in self.files]
        if not any(re.search(r"vocabulary\.(json|txt)$", f) for f in self.files):
            missing.append("*vocabulary.json")
        return missing

    def size_mb(self, family: str) -> int:
        return max(1, round(sum(self.files.get(f, 0) for f in self.files_for(family)) / 1_000_000))


def _parse_repo(text: str) -> str:
    text = text.strip().rstrip("/")
    m = re.match(r"^(?:https?://)?(?:www\.)?huggingface\.co/([^/\s]+/[^/\s]+)", text)
    if m:
        return m.group(1)
    if re.fullmatch(r"[\w.-]+/[\w.-]+", text):
        return text
    raise TranslationError("Write a Hugging Face model as owner/name, or paste its link (https://huggingface.co/owner/name).")


def _list_repo(repo: str) -> dict[str, int]:
    url = f"https://huggingface.co/api/models/{repo}/tree/main?recursive=true"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "LiveLang"}), timeout=20) as r:
            tree = json.load(r)
    except urllib.error.HTTPError as ex:
        if ex.code in (401, 404):
            raise TranslationError(f"Hugging Face has no public model called \"{repo}\".") from ex
        raise TranslationError(f"Hugging Face answered HTTP {ex.code}.") from ex
    except Exception as ex:
        raise TranslationError(f"Couldn't reach Hugging Face: {ex}") from ex
    return {f["path"]: int(f.get("size") or 0) for f in tree if f.get("type") == "file"}


def _list_folder(folder: Path) -> dict[str, int]:
    if not folder.is_dir():
        raise TranslationError(f"Folder not found: {folder}")
    return {p.relative_to(folder).as_posix(): p.stat().st_size for p in folder.rglob("*") if p.is_file()}


def _guess_family(files: dict[str, int], name: str, folder: Path | None) -> str:
    low = name.lower()
    if "spm/spm.ja.nopretok.model" in files:
        return "sugoi"
    if "source.spm" in files and "target.spm" in files:
        return "marian"
    if "spiece.model" in files or "madlad" in low:
        return "madlad"
    if "m2m" in low:
        return "m2m100"
    if folder is not None:  # NLLB and M2M100 share the tokenizer file: look at their language tokens
        for vocab in ("shared_vocabulary.json", "shared_vocabulary.txt"):
            if (folder / vocab).exists():
                return "m2m100" if "__en__" in (folder / vocab).read_text("utf-8", "ignore") else "nllb"
    return "nllb" if "nllb" in low or "sentencepiece.bpe.model" in files else "marian"


def _guess_pair(name: str) -> tuple[str, str] | None:
    if name.lower().find("sugoi") >= 0:
        return ("ja", "en")
    m = re.search(r"opus-mt-(?:tc-big-)?([a-z]{2,3})-([a-z]{2,3})(?![a-z])", name.lower())
    if m and m.group(1) in _OPUS_CODES and m.group(2) in _OPUS_CODES:
        return _OPUS_CODES[m.group(1)], _OPUS_CODES[m.group(2)]
    return None


def inspect_source(text: str, local: bool) -> Inspection:
    """Look at a Hugging Face repo (or a local folder) and guess what kind of CTranslate2 model it holds.
    Blocking (network). Raises TranslationError with a user-readable reason."""
    if local:
        folder = Path(text.strip().strip('"'))
        files, source, name = _list_folder(folder), str(folder), folder.name
    else:
        folder, source = None, _parse_repo(text)
        files, name = _list_repo(source), source.split("/")[1]
    if "model.bin" not in files:
        hint = "" if local else " Search Hugging Face for the model's name plus \"ctranslate2\" or \"ct2\"."
        raise TranslationError(
            "This is not a CTranslate2 model (there is no model.bin). LiveLang runs CTranslate2 models only;"
            " most OPUS-MT, NLLB and M2M100 models can be converted with ct2-transformers-converter." + hint
        )
    family = _guess_family(files, name, folder)
    return Inspection(source, local, files, family, _guess_pair(name) if family in PAIR_FAMILIES else None, name)


def custom_specs() -> list[ModelSpec]:
    global _custom_cache
    if _custom_cache is None:
        _custom_cache = []
        try:
            for d in json.loads(CUSTOM_PATH.read_text("utf-8")):
                pairs = tuple(tuple(p) for p in d["pairs"]) if d.get("pairs") else None
                _custom_cache.append(ModelSpec(
                    id=d["id"], name=d["name"], family=d["family"], repo=d.get("repo", ""),
                    files=tuple(d.get("files", ())), extra=tuple(tuple(e) for e in d.get("extra", ())),
                    size_mb=int(d.get("size_mb", 0)), pairs=pairs, license="check the model's own page",
                    summary=d.get("summary", ""), custom=True, local_path=d.get("local_path", ""),
                ))
        except FileNotFoundError:
            pass
        except Exception:
            pass  # a broken file must not stop the app; the user can re-add their models
    return list(_custom_cache)


def _save_custom(specs: list[ModelSpec]) -> None:
    global _custom_cache
    APP_DIR.mkdir(parents=True, exist_ok=True)
    data = [
        {"id": s.id, "name": s.name, "family": s.family, "repo": s.repo, "files": list(s.files),
         "extra": [list(e) for e in s.extra], "size_mb": s.size_mb,
         "pairs": [list(p) for p in s.pairs] if s.pairs else None, "summary": s.summary, "local_path": s.local_path}
        for s in specs
    ]
    CUSTOM_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
    _custom_cache = list(specs)


def add_custom(insp: Inspection, family: str, name: str, pair: tuple[str, str] | None) -> ModelSpec:
    """Store a model the user added. `pair` is required for pair families (marian, sugoi)."""
    if family in PAIR_FAMILIES and not pair:
        raise TranslationError("Choose which language this model translates from and to.")
    if missing := insp.missing_for(family):
        raise TranslationError(f"This doesn't look like a {FAMILIES[family].split(' —')[0]} model: missing {', '.join(missing)}.")
    slug = re.sub(r"[^a-z0-9]+", "-", (insp.name if insp.local else insp.source).lower()).strip("-")[-60:]
    taken = {s.id for s in all_specs()}
    mid, n = f"custom-{slug}", 2
    while mid in taken:
        mid, n = f"custom-{slug}-{n}", n + 1
    extra = (_NLLB_SPM,) if family == "nllb" and "sentencepiece.bpe.model" not in insp.files else ()
    where = f"the folder {insp.source}" if insp.local else f"huggingface.co/{insp.source}"
    spec = ModelSpec(
        id=mid, name=name.strip() or insp.name, family=family, repo="" if insp.local else insp.source,
        files=insp.files_for(family), extra=extra, size_mb=insp.size_mb(family),
        pairs=(tuple(pair),) if family in PAIR_FAMILIES else None, license="check the model's own page",
        summary=f"Added by you from {where} ({FAMILIES[family].split(' —')[0]}).",
        custom=True, local_path=insp.source if insp.local else "",
    )
    _save_custom([*custom_specs(), spec])
    return spec


def remove_custom(spec: ModelSpec) -> None:
    delete(spec)
    _save_custom([s for s in custom_specs() if s.id != spec.id])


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


_TEST_LINES = {
    "ja": "このイベントをスキップしますか？", "ko": "이 이벤트를 건너뛰시겠습니까?", "zh-CN": "要跳过这个事件吗？",
    "zh-TW": "要跳過這個事件嗎？", "en": "Do you want to skip this event?", "es": "¿Quieres saltarte este evento?",
    "fr": "Voulez-vous passer cet événement ?", "de": "Möchtest du dieses Ereignis überspringen?",
    "pt": "Quer pular este evento?", "ru": "Хотите пропустить это событие?",
}


def test_model(spec: ModelSpec, source: str = "ja", target: str = "en") -> tuple[str, str]:
    """Load the model on the CPU and translate one line. Returns (input, output); raises on failure.
    Used to check a model the user added before trusting it."""
    if spec.pairs:
        source, target = spec.pairs[0]
    elif source == target or source not in NLLB_CODES or target not in NLLB_CODES:
        source, target = "ja", "en"
    line = _TEST_LINES.get(source, _TEST_LINES["en"])
    out = OfflineTranslator.run(spec, OfflineTranslator.build(spec, "cpu"), [line], source, target)[0]
    if not out.strip() or out.count("⁇") >= max(1, len(out) // 6):
        raise TranslationError(f"the model loads but its output is garbage (\"{out[:40]}\"): wrong model type or tokenizer?")
    return line, out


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
