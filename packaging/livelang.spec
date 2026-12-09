# PyInstaller spec: builds dist/LiveLang/LiveLang.exe (onedir, no console).
# Run through build.bat, from the repo root.
import os

from PyInstaller.utils.hooks import collect_all

ICON = os.path.join(SPECPATH, "..", "livelang", "assets", "icon.ico")
datas, binaries, hiddenimports = [(os.path.join(SPECPATH, "..", "livelang", "assets"), "livelang/assets")], [], []
for pkg in ("rapidocr", "onnxruntime", "ctranslate2", "windows_capture", "sentencepiece"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis(
    ["launcher.py"],
    pathex=[".."],
    datas=datas,
    binaries=binaries,
    hiddenimports=hiddenimports + ["win32timezone"],
    excludes=["tkinter", "matplotlib", "pytest", "IPython", "PySide6.QtWebEngineCore", "PySide6.QtQml"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="LiveLang", console=False, icon=ICON)
coll = COLLECT(exe, a.binaries, a.datas, name="LiveLang")
