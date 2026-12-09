# PyInstaller spec: builds dist/LiveLang/LiveLang.exe (onedir, no console).
# Run through build.bat, from the repo root.
from PyInstaller.utils.hooks import collect_all

datas, binaries, hiddenimports = [], [], []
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
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="LiveLang", console=False)
coll = COLLECT(exe, a.binaries, a.datas, name="LiveLang")
