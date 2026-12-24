# PyInstaller spec: pyinstaller installer/abyss.spec
import os
ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
icon = os.path.join(ROOT, "assets", "icons", "abyss.ico")

a = Analysis(
    [os.path.join(ROOT, "main.py")],
    pathex=[ROOT],
    datas=[(os.path.join(ROOT, "config"), "config"), (os.path.join(ROOT, "assets"), "assets")],
    hiddenimports=["win32com.client", "pythoncom", "pywintypes", "win32pdh", "pynvml", "sounddevice",
                   "faster_whisper", "winsdk"],
    excludes=["tkinter", "matplotlib", "scipy", "pandas", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
              "PySide6.Qt3DCore", "PySide6.QtQuick", "PySide6.QtQml"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Abyss", console=False,
          icon=icon if os.path.exists(icon) else None, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="Abyss")
