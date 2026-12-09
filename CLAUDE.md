# LiveLang — Real-time screen OCR + translation

## What this is
A Windows desktop app that captures a specific application window (or a user-selected
region of it), detects on-screen text, OCRs it and translates it in near real time.

- **First use case:** Fate/Grand Order (JP) running in an Android emulator on PC, JP → EN/ES.
- **But the app must be generic:** nothing FGO-specific in core code. Game-specific
  things (dialogue box region, glossaries) live in user **profiles** (config files).
- **UI language: English.** Code, comments, and docs in English.
  (The project owner speaks Spanish — talk to them in Spanish.)
- **Budget: 100% free for now.** No paid APIs. Paid options (LLM / vision models) may be
  added later as optional plugins — keep the backends pluggable.

## Core requirements
1. **Window capture** of a chosen window (pick from a list of open windows), working even
   if the window is partially covered. User can **draw/adjust a capture region** inside it.
2. **GPU auto-detection** on startup: detect if a usable GPU is present (vendor unknown —
   may be NVIDIA, AMD or Intel), use it for OCR/translation if possible, and **tell the user**
   which mode is active (e.g. "GPU detected: NVIDIA RTX 3060 — using GPU acceleration" /
   "No compatible GPU — running on CPU, expect slower results"). Always fall back to CPU.
3. **Modes:**
   - **Story / Dialogue mode** — watches only a fixed region (the dialogue box). Waits until
     the frame is stable (typewriter animation finished) before OCR. Fast and accurate.
   - **Battle / Full-screen mode** — detects text anywhere in the capture region. Stylized
     text (yellow on red, varying sizes, effects) — lower accuracy is expected.
   - **Snapshot — "Translate this moment"** — global hotkey freezes the current frame and
     runs the most thorough pass on it (full detection, best models), shown as a pinned
     entry in the chat. Very useful for text that flashes briefly in battles.
4. **Display (chosen design = side chat panel, "option 2"):**
   - Main view = the game; to the right, a **Twitch-style chat panel** with translations.
   - Each detected text region is outlined on the preview with a box and a **number**
     (①②③…). The matching chat message shows the same number and box color.
   - **The number is the primary identifier**, color is secondary (games use lots of
     red/yellow, so color alone is ambiguous). Use a palette distinct from common UI colors.
   - Chat keeps **history** so short-lived text can be read afterwards.
   - **Later (option 1):** optional transparent overlay that draws translations directly on
     top of the original text (click-through window). Dialogue mode first. Not in MVP.

## Pipeline
```
capture (WGC) → change detection → [stability wait] → text detection → OCR
             → filter/merge boxes → dedupe/cache → translate → UI (boxes + chat)
```
- **Change detection:** cheap frame diff (downscaled grayscale) per region; skip OCR if
  nothing changed. Don't re-translate identical text (hash cache).
- **Furigana:** small text boxes sitting directly above bigger ones are ruby text — drop
  them before OCR merge.
- **Cache / glossary:** translations cached by normalized source text (persist to disk).
  Profiles can supply a glossary (names, terms) applied before/after translation.
- Run capture, OCR and translation in separate worker threads/processes; UI never blocks.

## Proposed stack (all free / local)
| Part | Choice | Notes |
|---|---|---|
| Language | Python 3.11+ | |
| UI | PySide6 (Qt) | preview + chat panel + region selector + settings |
| Capture | `windows-capture` (Windows Graphics Capture) | `dxcam`/`mss` as fallback |
| Image ops | OpenCV, NumPy | diff, preprocessing (contrast, outline removal for stylized text) |
| Text detection + OCR | **RapidOCR** (PaddleOCR models on ONNX Runtime) | Japanese models; `onnxruntime-directml` → works on any GPU vendor on Windows |
| OCR (stylized/vertical JP) | **manga-ocr** (optional, torch) | recognition only, great on manga/game fonts; used in Snapshot mode |
| Translation (offline) | CTranslate2 JP→EN model (e.g. Sugoi / opus-mt ja-en) | GPU if available |
| Translation (online, free) | Google Translate public gtx endpoint (own client) | current default; no key |
| GPU detection | ONNX Runtime providers + `torch.cuda` (if installed) + WMI/DXGI adapter name | report vendor + model to user |

All OCR and translation backends sit behind small interfaces (`OcrEngine`, `Translator`)
so paid options (DeepL, Claude/GPT vision) can be dropped in later.
Source and target languages are configurable — not hardcoded to JP→EN.

## Profiles (per game/app)
JSON/YAML per target app: window title match, saved regions per mode (e.g. dialogue box),
hotkeys, glossary, preferred engines. FGO is just the first profile.

## Roadmap
1. ✅ **MVP:** window picker + region selector + Story mode + side chat with numbered boxes
   + GPU detection notice + translation cache. (Translation uses free Google for now;
   an offline translator is still pending.)
2. ✅ Snapshot hotkey ("Translate this moment", F9) — freezes the preview with its boxes.
3. 🟡 Battle / full-screen mode: works (grouping, dedupe, script filter). Still to do:
   stylized-text preprocessing, merging stacked short labels (バトル/メニュー).
4. Profiles + glossary editor (regions per window+mode are already saved).
   Glossary matters: machine translation of game terms is literal (残り1体 → "1 body left").
5. Optional overlay mode (option 1).
6. Optional paid backends (LLM translation, vision-model OCR) — only if free quality isn't enough.
7. ✅ Offline translators (CTranslate2) chosen/downloaded by the user in "Translation models…".

## Current implementation (v0.1)
Run: `setup.bat` once, then `run.bat` (or `.venv\Scripts\python -m livelang`).
**Use Python 3.12** for the venv — the system default 3.15 lacks wheels for these packages.

| Module | Role |
|---|---|
| `livelang/capture.py` | window list (pywin32) + `WindowSource` (windows-capture/WGC), crops title bar via DWM frame bounds |
| `livelang/change.py` | `StabilityDetector`: fires when region changed then settled; `max_wait_s` for battle |
| `livelang/ocr.py` | `RapidOcrEngine`, provider benchmark, furigana drop, line grouping, script filter |
| `livelang/translate.py` | `GoogleFreeTranslator` (gtx, batched), `MyMemoryTranslator`, `FallbackTranslator` (per-backend exponential cooldown; notices go to the chat), `TranslationCache` |
| `livelang/models.py` | Catalog (`CATALOG` of `ModelSpec`) + downloader + `OfflineTranslator` for optional offline CTranslate2 models (OPUS-MT ja/zh/ko→en ~155 MB; **Sugoi v4 ja→en 1.1 GB, best for games**; NLLB 600M/1.3B/3.3B CC-BY-NC; MADLAD-400 3B Apache-2.0). `tune_device` benchmarks CPU vs GPU per model. Stored in `%APPDATA%\LiveLang\models` |
| `livelang/cuda.py` | Detects NVIDIA GPU/driver, checks CTranslate2 CUDA support, one-click install of cuBLAS (pinned `nvidia-cublas-cu12==12.9.2.10`, ~555 MB) into `%APPDATA%\LiveLang\cuda` |
| `livelang/filters.py` | Generic OCR filters: `StaticTextFilter` (buttons/HUD = same spot, similar text, many reads), profile `ignore_patterns`, single-glyph noise, fuzzy dedupe |
| `livelang/pipeline.py` | background loop thread → Qt signals; batches translations per frame |
| `livelang/hotkey.py` | global hotkey via `RegisterHotKey` in its own message-loop thread |
| `livelang/ui/` | `main_window`, `preview` (frame + region + numbered boxes, region drag), `chat`, `models_dialog` (download/select offline models with pros/cons) |
| `tools/` | `video_test.py` (plays a video in real time through the real Pipeline), `probe_lines.py` (raw OCR lines of video frames), `try_image.py` (OCR on files), `fake_game.py` (window cycling images), `smoke_test.py` (drives the real UI, saves screenshots), `probe_ocr.py` |

Settings/cache: `%APPDATA%\LiveLang\settings.json`, `translation_cache.json`.
Test images: `RefImages/` (FGO JP screenshots).

### Findings worth remembering
- **Google's free gtx endpoint rate-limits hard (HTTP 429, later a captcha redirect) in battle mode** (dozens of
  distinct OCR strings per scene). Hence the `FallbackTranslator` chain. MyMemory works as backup (~5000 chars/day,
  one request per text). The real fix is an offline model: own CTranslate2 backend (`models.py`); `argostranslate` was rejected
  because it pulls `torch` via `stanza` (GBs). Measured on CPU: OPUS-MT ~20 ms/line, NLLB-600M ~130 ms/line.
  **CUDA (CTranslate2) needs NVIDIA's cuBLAS, not shipped in the wheel**; the newest cuBLAS has no Windows wheel (pin the version). GPU kernels need ~6 warm-up
  batches: un-warmed GPU looked 5-10× *slower* than CPU. Warmed, RTX 4060 vs CPU per line: OPUS 8 vs 20 ms, Sugoi 10 vs 43-56 ms, MADLAD-3B 149 vs 393 ms.
  Sugoi v4 on GPU in the real battle video: 0 errors, median 0.2 s translation latency, much better than OPUS (see `tools/bench_models.py`).
  Marian models need an explicit `</s>` on the source tokens or they loop. HF repo `gaudi/opus-mt-en-es-ctranslate2` has no model.bin.
- Story mode must not hardcode game UI words (SKIP/AUTO/LOG): `StaticTextFilter` learns buttons by behaviour;
  app-specific leftovers go in the profile's `ignore_patterns` (edit settings.json; no UI yet).
- Real gameplay recording (RefImages/*.mp4, git-ignored) tested with `tools/video_test.py`: story OCR ~0.2–0.4 s,
  battle full-frame OCR ~0.4–1.4 s in the harness.
- The default RapidOCR model (PP-OCRv6 `ch`, small) reads Japanese + Latin well; no need for the `japan` rec model so far.
- **DirectML is ~5× faster than CPU** (full 1338×740 battle frame: ~300 ms vs ~1600 ms on RTX 4060)
  **but only after warm-up per input shape** — each new shape costs ~1 s. Hence the
  recognizer width is rounded up to 160-px buckets (`_patch_rec_width_buckets`), and the
  provider benchmark uses varied inputs. The benchmark winner is cached per adapter+runtime.
- `onnxruntime-directml` covers NVIDIA/AMD/Intel. CUDA (`onnxruntime-gpu`) is not installed
  (conflicts with the DirectML package; huge download) — DirectML is good enough for now.
- Det must use `limit_type=max`: the default `min/736` upscales small regions and is slow.
- `deep-translator`'s Google backend failed (TooManyRequests on first call); direct gtx endpoint works.
- For source languages with their own script (ja/zh/ko/ru), text without that script is
  skipped (e.g. "NP" was being translated to "notario público").

## Constraints
- Screen-reading only: **never** read or modify game memory or hook into the game process
  (avoids anti-cheat / ToS issues).
- Expected accuracy: dialogue >90%; stylized battle text ~50–80%. Target latency for
  dialogue ~0.5–1.5 s.

## Open questions
- Friend's exact GPU model (unknown — hence auto-detection).
- Which emulator (BlueStacks / MuMu / LDPlayer) — affects window capture quirks.
