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
| Translation (offline) | CTranslate2 models chosen by the user: Sugoi v4 / OPUS-MT / NLLB / MADLAD | CPU, or NVIDIA GPU via CUDA (auto-benchmarked per model) |
| Translation (online, free) | Google gtx endpoint → MyMemory (fallback chain) | no key; Google rate-limits hard (429) |
| GPU detection | ONNX Runtime providers + `torch.cuda` (if installed) + WMI/DXGI adapter name | report vendor + model to user |

All OCR and translation backends sit behind small interfaces (`OcrEngine`, `Translator`)
so paid options (DeepL, Claude/GPT vision) can be dropped in later.
Source and target languages are configurable — not hardcoded to JP→EN.

## Profiles (per game/app)
JSON/YAML per target app: window title match, saved regions per mode (e.g. dialogue box),
hotkeys, glossary, preferred engines. FGO is just the first profile.

## Roadmap
1. ✅ **MVP:** window picker + region selector + Story mode + side chat with numbered boxes
   + GPU detection notice + translation cache.
2. ✅ Snapshot hotkey ("Translate this moment", F9) — freezes the preview with its boxes.
3. 🟡 Battle / full-screen mode: works (grouping, dedupe, script filter, noise filter). Still to do:
   stylized-text preprocessing, merging stacked short labels (バトル/メニュー).
4. ⬜ Profiles + glossary editor (regions per window+mode are already saved; `ignore_patterns` exists but has no UI).
   Glossary matters: machine translation of game terms is literal (残り1体 → "1 body left",
   陣地作成 → "Circumstances Creation", アーツ → "Alts").
5. ⬜ Optional overlay mode (option 1).
6. ⬜ Optional paid backends (LLM translation, vision-model OCR) — only if free quality isn't enough.
7. ✅ Offline translators (CTranslate2) chosen/downloaded by the user in "Translation models…",
   with optional NVIDIA GPU acceleration (CUDA libs installed on request).

## Status log
### 2026-12-09 — first test with real gameplay (RefImages/*.mp4, 14:47, FGO JP, 1858×934)
Friend's segments of interest: 0:35–1:40, 2:00–4:00, 4:08–4:28, 5:04–6:15 (story), **7:20–8:10 (battle, IMPORTANT)**,
9:15–13:28. Replayed in real time through the real `Pipeline` with `tools/video_test.py`.
Done today (all committed):
- Test harness `tools/video_test.py` (+ `probe_lines.py`, `bench_models.py`); mp4s are git-ignored.
- **Translator fallback chain** (Google → MyMemory → offline model) with per-backend exponential cooldown and chat notices.
- **Generic filters** (`filters.py`): static-UI learner, profile `ignore_patterns`, single-glyph noise drop, fuzzy dedupe.
- **Offline models** (`models.py`, `ui/models_dialog.py`): catalog with pros/cons, download/cancel/delete/select,
  "prefer offline" option. **CUDA** (`cuda.py`): detect → one-click install → per-model CPU/GPU benchmark.
- Story settle time 0.35 → 0.55 s (typewriter pauses at punctuation).

### Pending (next steps, roughly by value)
1. **Glossary** (per profile, applied before/after translation) + UI to edit it and `ignore_patterns`. Biggest quality win for game terms and OCR typos.
2. **Story mode: separate the speaker name from the dialogue** (name tag sits left/above the text; today it is glued: "マシュあ、はい。…"). Show as "Mashu: …".
3. **Default model policy**: proposal — Sugoi v4 for ja→en, MADLAD-3B (Apache-2.0) for ja→es. Compare MADLAD vs NLLB on ja→es with game lines (only ja→en was benchmarked). Verify Sugoi's NTT license before any distribution.
4. **Battle mode**: OCR noise still reaches translation (`チャージタ仏6`, `メ二ュ`); add fuzzy-match against a profile vocabulary, min-confidence per block, merge stacked labels. Consider running OCR only on changed sub-regions (full frame 0.3–1.4 s).
5. **Re-run all 6 segments with Sugoi** and judge quality; only 0:35–1:40 was translated by Google before it blocked us, and 7:20–8:10 with OPUS/Sugoi.
6. Chat UX for typewriter partials (update the previous message instead of adding a new one) and for offline model load time (first batch ≈ 2 s).
7. Verify the CUDA install from a clean machine (only tested with a warm pip cache; ~555 MB real download), and behaviour when VRAM is short (OCR on DirectML + model on CUDA share the GPU).
8. ~~Dependencies~~ done: requirements.txt pins the tested versions, uses `PySide6-Essentials` (no WebEngine); verified in a clean venv (728 MB, app starts). Still untested: a different PC.
9. Open questions below (emulator, friend's GPU).

## Current implementation (v0.1)
Run: `setup.bat` once, then `run.bat` (or `.venv\Scripts\python -m livelang`).
**Use Python 3.12** for the venv — the system default 3.15 lacks wheels for these packages.

| Module | Role |
|---|---|
| `livelang/capture.py` | window list (pywin32) + `WindowSource` (windows-capture/WGC), crops title bar via DWM frame bounds |
| `livelang/change.py` | `StabilityDetector`: fires when region changed then settled; `max_wait_s` for battle |
| `livelang/ocr.py` | `RapidOcrEngine`, provider benchmark, furigana drop, line grouping, script filter |
| `livelang/translate.py` | `GoogleFreeTranslator` (gtx, batched), `MyMemoryTranslator`, `FallbackTranslator` (per-backend exponential cooldown; notices go to the chat), `TranslationCache` |
| `livelang/models.py` | Catalog (`CATALOG` of `ModelSpec`) + downloader + `OfflineTranslator` for optional offline CTranslate2 models (OPUS-MT ja/zh/ko→en ~155 MB; **Sugoi v4 ja→en 1.1 GB, best for games**; OPUS-MT Big ko→en ~850 MB and ko→es 83 MB (both good); NLLB 600M/1.3B/3.3B CC-BY-NC; M2M100 418M/1.2B MIT; MADLAD-400 3B Apache-2.0). The models dialog has one page (tab) per source language + "Multilingual" + "Custom": users add any CTranslate2 model from a Hugging Face repo or a local folder (`inspect_source` guesses the family from files/name, `add_custom` stores it in `%APPDATA%\LiveLang\custom_models.json`, `test_model` translates one line to check it; local folders are used in place and never deleted). `tune_device` benchmarks CPU vs GPU per model. Stored in `%APPDATA%\LiveLang\models` |
| `livelang/cuda.py` | Detects NVIDIA GPU/driver, checks CTranslate2 CUDA support, one-click install of cuBLAS (pinned `nvidia-cublas-cu12==12.9.2.10`, ~555 MB) into `%APPDATA%\LiveLang\cuda` |
| `livelang/filters.py` | Generic OCR filters: `StaticTextFilter` (buttons/HUD = same spot, similar text, many reads), profile `ignore_patterns`, single-glyph noise, fuzzy dedupe |
| `livelang/pipeline.py` | background loop thread → Qt signals; batches translations per frame |
| `livelang/hotkey.py` | global hotkey via `RegisterHotKey` in its own message-loop thread |
| `livelang/ui/` | `main_window`, `preview` (frame + region + numbered boxes, region drag), `chat`, `models_dialog` (download/select offline models with pros/cons) |
| `tools/` | `video_test.py` (plays a video in real time through the real Pipeline; `--mode story|battle --offline ID --device cpu|cuda`), `probe_lines.py` (raw OCR lines of video frames), `bench_models.py` (download + quality/speed of offline models), `try_image.py` (OCR on files), `fake_game.py` (window cycling images), `smoke_test.py` (drives the real UI, saves screenshots), `probe_ocr.py` |

**Installer:** `build.bat` → PyInstaller (`packaging/livelang.spec`, onedir) → Inno Setup (`packaging/installer.iss`) → `dist\LiveLang-Setup.exe` (~155 MB,
per-user install, bundles its own Python — end users need nothing). Needs Inno Setup 6 (`winget install JRSoftware.InnoSetup`).
`LiveLang.exe --selftest out.txt [image]` checks OCR/imports without the UI. CUDA libs are fetched straight from PyPI (no pip in a frozen app).
Unsigned → SmartScreen warning. Not yet tested: running the installer itself, or on a clean PC.

Settings/cache: `%APPDATA%\LiveLang\settings.json`, `translation_cache.json`.
Offline models: `%APPDATA%\LiveLang\models\<id>`; CUDA libs: `%APPDATA%\LiveLang\cuda`.
Test material: `RefImages/` (FGO JP screenshots + gameplay `.mp4`; local only, git-ignored — copyrighted game content, never commit it).

### Findings worth remembering
**Translation backends**
- **Google's free gtx endpoint rate-limits hard** (HTTP 429, later a captcha redirect on the IP) in battle mode: dozens of
  distinct OCR strings per scene, and OCR flicker makes "new" strings that miss the cache. Hence the `FallbackTranslator` chain.
  MyMemory works as backup (~5000 chars/day per IP, one request per text — not enough for continuous battle). Lingva is behind Cloudflare.
- `deep-translator`'s Google backend failed (TooManyRequests on first call); direct gtx endpoint works (until it doesn't).
- Rejected `argostranslate`: it pulls `torch` via `stanza` (multi-GB). Own CTranslate2 backend instead (`ctranslate2` + `sentencepiece` only).

**Offline models (CTranslate2, measured on this PC: RTX 4060 8 GB)**
- Per line, CPU / GPU(warmed): OPUS-MT 20 / 8 ms · Sugoi v4 43–56 / 10 ms · NLLB-1.3B ~530 ms CPU · MADLAD-3B 393 / 149 ms.
- **Quality on game lines**: Sugoi v4 ≫ OPUS-MT (OPUS hallucinates on long skill descriptions, e.g. "We're going to have to do
  something about it."). MADLAD-3B and NLLB-1.3B are fluent but slower; NLLB is CC-BY-NC, MADLAD is Apache-2.0, Sugoi has a custom NTT license.
- Sugoi v4 on GPU in the real battle video (7:20–8:10): 70 translations, 0 errors, median latency 0.2 s.
- **CUDA**: CTranslate2 sees the GPU (`get_cuda_device_count`) but fails with `cublas64_12.dll not found` until NVIDIA's cuBLAS
  is installed. Latest `nvidia-cublas-cu12` has no Windows wheel → pin `12.9.2.10`; `nvidia-cuda-runtime-cu12` is not needed.
  Install with `pip --target %APPDATA%\LiveLang\cuda` and `os.add_dll_directory` + PATH. cuDNN not needed for translation.
- **GPU kernels need ~6 warm-up batches**; un-warmed, the GPU looked 5–10× *slower* than the CPU. Never decide CPU vs GPU
  without warming up, and never assume the GPU wins — benchmark per model (`models.tune_device`, only picks GPU if ≥20 % faster).
- Marian (OPUS) models need an explicit `</s>` on the source tokens or they loop endlessly. NLLB needs the src language code
  prefix + `target_prefix`; MADLAD needs a `<2xx>` tag. HF repo `gaudi/opus-mt-en-es-ctranslate2` has no `model.bin` (unusable).
- Korean (measured on CPU): OPUS-MT Big ko→en (`eskara1398/...-ct2`) is excellent at ~17 ms/line — the float16 conversion
  `ooeoeo/opus-mt-tc-big-ko-en-ct2-float16` outputs only "⁇" (bad vocab), don't use it. OPUS-MT ko→es (83 MB) is surprisingly good.
  M2M100 needs `__xx__` src token + `</s>` and `target_prefix [__yy__]` (same layout as NLLB); 418M ~65 ms, 1.2B ~140 ms/line, literal.
- Model downloads are fast (~40 MB/s here); models live in `%APPDATA%\LiveLang\models` (≈9 GB if all are installed).

**Real gameplay (tools/video_test.py)**
- Story OCR ~0.2–0.4 s after the text settles; battle full-frame OCR 0.3–1.4 s (varies with scene and GPU contention).
- Story mode without a drawn region reads game UI too ("SKIP", "AUTO", "LOG"). Don't hardcode those words (the app is generic):
  `StaticTextFilter` learns static buttons by behaviour (same spot, similar text, ≥5 reads, tolerant to OCR flicker like SKIP/SKIPW);
  app-specific leftovers go in the profile's `ignore_patterns`. Drawing the dialogue region is still the best fix.
- OCR garbage on stylized battle text: icons read as single kanji (米, 口), `チャージ` → `チャージタ仏`; single-glyph noise is dropped,
  fuzzy dedupe stops flicker from creating new chat messages.
- Qt gotcha for test scripts: signals emitted from the pipeline thread to plain callables are queued — the main thread must pump
  `QCoreApplication.processEvents()`. Also set `PYTHONIOENCODING=utf-8` when printing Japanese on Windows.

**OCR / GPU (earlier work)**
- The default RapidOCR model (PP-OCRv6 `ch`, small) reads Japanese + Latin well; no need for the `japan` rec model so far.
- **DirectML is ~5× faster than CPU** (full 1338×740 battle frame: ~300 ms vs ~1600 ms on RTX 4060)
  **but only after warm-up per input shape** — each new shape costs ~1 s. Hence the
  recognizer width is rounded up to 160-px buckets (`_patch_rec_width_buckets`), and the
  provider benchmark uses varied inputs. The benchmark winner is cached per adapter+runtime.
- `onnxruntime-directml` covers NVIDIA/AMD/Intel. `onnxruntime-gpu` (CUDA) is not installed
  (conflicts with the DirectML package; huge download) — DirectML is good enough for now.
- Det must use `limit_type=max`: the default `min/736` upscales small regions and is slow.
- For source languages with their own script (ja/zh/ko/ru), text without that script is
  skipped (e.g. "NP" was being translated to "notario público").

## Design ("neon gamer" theme)
All look-and-feel lives in `livelang/ui/theme.py` (tokens + global stylesheet); motion in `livelang/ui/effects.py`;
language flags in `livelang/ui/flags.py`. Rules for any new UI:
- **Use the tokens**, never hard-coded hex colours: `BG`/`SURFACE`/`SURFACE_2`/`RAISED` backgrounds, `BORDER`/`BORDER_HI`,
  `TEXT`/`TEXT_MUTED`/`TEXT_DIM`. Accents: **cyan = primary**, **magenta = secondary**, lime = ok, amber = warning,
  red = error. Neon marks what is interactive or important, never large flat areas.
- Buttons pick a look with `setProperty("variant", ...)`: `primary` (Start), `mode`, `accent`, `ghost`, `danger`.
  Avoid per-widget stylesheets unless the colour is data (e.g. a box colour).
- Headings: Bahnschrift, capitals, letter-spaced (`panelTitle`, `groupTitle` object names). Body: Segoe UI.
- Motion is subtle and quick (`FAST_MS` 130, `NORMAL_MS` 200): fades, glows. Tooltips are the animated `NeonToolTip`
  (installed app-wide); hover glow via `effects.glow_on_hover`; chat items `effects.fade_in`; Start pulses while running.
  Graphics effects are removed when idle (crisp text, no offscreen cost).
- Every option in Options gets a "?" (`help.with_help`) instead of a tooltip on the control.
- The box palette (`pipeline.PALETTE`) is separate: it must stay distinct from common game UI colours.

## Constraints
- Screen-reading only: **never** read or modify game memory or hook into the game process
  (avoids anti-cheat / ToS issues).
- Expected accuracy: dialogue >90%; stylized battle text ~50–80%. Target latency for
  dialogue ~0.5–1.5 s.

## Open questions
- Friend's exact GPU model (unknown — hence auto-detection).
- Which emulator (BlueStacks / MuMu / LDPlayer) — affects window capture quirks.
