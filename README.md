# LiveLang

Real-time screen OCR and translation for Windows. LiveLang captures a window you pick
(or a region of it), reads the text on screen and shows the translation in a chat panel
next to a live preview, in near real time.

It works with any window (apps, videos, documents, emulators or games) and any language
pair it has models for.

**Tech stack:** Python 3.12, PySide6 (Qt), OpenCV, RapidOCR on ONNX Runtime with DirectML
(GPU or CPU), Windows Graphics Capture, CTranslate2 + Hugging Face models for offline
translation, PyInstaller + Inno Setup installer, auto-update from GitHub Releases.

![LiveLang translating a Japanese document in real time: numbered boxes on the preview, translations in the chat](docs/screenshot-translation.png)

<details>
<summary>Options panel</summary>

![LiveLang options: capture, translation, preview and detection timing](docs/screenshot-options.png)

</details>

- **Free and local by default.** No paid APIs, no account. Online translation uses free
  public services; offline models run entirely on your PC.
- **Screen-reading only.** LiveLang never reads or modifies another program's memory and
  never hooks into its process.

## Features

- **Window capture** through Windows Graphics Capture: works even when the window is
  partly covered. Draw a capture region inside it; regions are saved per window and mode.
- **Numbered boxes + chat.** Each detected text block is outlined on the preview with a
  number (①②③…); the chat message with its translation carries the same number and colour.
  The chat keeps history, so text that flashed by can still be read.
- **Modes**
  - **Story** — watches a fixed region (e.g. a dialogue box) and waits until the text has
    finished appearing before reading it. Fast and accurate.
  - **Battle** — finds text anywhere in the region. Stylized text is harder; expect lower accuracy.
  - **Snapshot — "Translate this moment"** — press **F9** (global hotkey, works while another
    app has focus) to freeze the frame and run the most thorough pass on it.
- **GPU auto-detection.** OCR runs on any GPU (NVIDIA, AMD or Intel) through DirectML,
  with automatic CPU fallback. The app tells you which mode is active.
- **Translation**
  - Online: Google (free endpoint) → MyMemory, with automatic fallback and cooldown when
    a service rate-limits.
  - Offline: download a model from **Translation models…** — Sugoi v4 (best for Japanese
    → English), OPUS-MT, NLLB, MADLAD-400. Optional NVIDIA GPU acceleration (CUDA
    libraries installed with one click; CPU vs GPU is benchmarked per model).
  - Translations are cached on disk, so repeated text is never translated twice.
- **Noise filters** that learn static UI text (buttons, HUD), drop single-glyph OCR noise,
  skip text not in the source script and merge OCR flicker.
- **Auto-update** from GitHub Releases.

## Install

Download `LiveLang-Setup.exe` from the
[latest release](https://github.com/diegovergarabustamante-boop/LiveLang/releases/latest)
and run it. It installs per user and bundles everything it needs — no Python required.

The installer is not code-signed, so Windows SmartScreen may warn you: choose
**More info → Run anyway**.

Requirements: Windows 10 (version 1903 or later) or Windows 11, 64-bit.

## Quick start

1. Open the app or window you want to translate.
2. In LiveLang, pick its window from the list.
3. Choose the source and target languages and a mode (**Story** or **Battle**).
4. Optional but recommended for Story mode: drag a region over the dialogue box.
5. Press **Start**. Translations appear in the chat on the right.
6. Press **F9** at any time to translate the whole frame at that moment.

For better offline quality (and no rate limits), open **Translation models…**, download a
model for your language pair and select it.

## Run from source

Needs **Python 3.12** (newer versions may lack wheels for some dependencies).

```bat
setup.bat   :: once: creates .venv and installs requirements.txt
run.bat     :: starts the app
```

or `.venv\Scripts\python -m livelang`.

### Build the installer

```bat
build.bat
```

PyInstaller (`packaging/livelang.spec`) builds `dist\LiveLang\`, then Inno Setup
(`packaging/installer.iss`) produces `dist\LiveLang-Setup.exe`. Needs Inno Setup 6
(`winget install JRSoftware.InnoSetup`).

`LiveLang.exe --selftest out.txt [image]` checks OCR and imports without opening the UI.

## How it works

```
capture (WGC) → change detection → [stability wait] → text detection → OCR
             → filter/merge boxes → dedupe/cache → translate → UI (boxes + chat)
```

| Module | Role |
|---|---|
| `livelang/capture.py` | Window list and Windows Graphics Capture source |
| `livelang/change.py` | Frame-diff stability detector (waits for typewriter text to settle) |
| `livelang/ocr.py` | RapidOCR (PaddleOCR models on ONNX Runtime / DirectML), furigana removal, line grouping |
| `livelang/filters.py` | Static-UI learner, ignore patterns, noise and fuzzy-duplicate filters |
| `livelang/translate.py` | Online translators, fallback chain, translation cache |
| `livelang/models.py` | Offline CTranslate2 model catalog, downloader and translator |
| `livelang/cuda.py` | NVIDIA detection and on-demand cuBLAS install |
| `livelang/pipeline.py` | Background worker loop feeding the UI through Qt signals |
| `livelang/ui/` | PySide6 interface: preview, region selector, chat, options, model manager |
| `tools/` | Developer tools: video replay through the real pipeline, OCR probes, model benchmarks, UI smoke test |

OCR and translation sit behind small interfaces (`OcrEngine`, `Translator`), so other
backends can be added later.

## Data locations

| What | Where |
|---|---|
| Settings | `%APPDATA%\LiveLang\settings.json` |
| Translation cache | `%APPDATA%\LiveLang\translation_cache.json` |
| Offline models | `%APPDATA%\LiveLang\models\` (up to ~9 GB if you install them all) |
| CUDA libraries | `%APPDATA%\LiveLang\cuda\` |

## Known limitations

- Stylized text (outlined, coloured, effects) in Battle mode is read with ~50–80 % accuracy.
- The free Google endpoint rate-limits quickly under heavy use; an offline model avoids that.
- Domain-specific terms (names, jargon) are translated literally until glossary support lands.

## Roadmap

- Per-app profiles with a glossary editor
- Speaker name separated from dialogue in Story mode
- Optional transparent overlay that draws translations over the original text
- Optional paid backends (LLM translation, vision OCR)

## Model licenses

Offline models are downloaded by the user and keep their own licenses: OPUS-MT (CC-BY 4.0),
MADLAD-400 (Apache-2.0), NLLB (CC-BY-NC 4.0, non-commercial), Sugoi v4 (custom NTT license).
Check them before any redistribution.
