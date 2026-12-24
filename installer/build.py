"""Generate icons and build the Windows executable: python installer/build.py"""
import os
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)


def make_icons():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from abyss.interface.system_tray import make_icon
    app = QApplication.instance() or QApplication([])
    out = os.path.join(ROOT, "assets", "icons")
    os.makedirs(out, exist_ok=True)
    icon = make_icon(256)
    ok_png = icon.pixmap(256, 256).save(os.path.join(out, "abyss.png"))
    ok_ico = icon.pixmap(256, 256).save(os.path.join(out, "abyss.ico"), "ICO")
    print("icons:", "png" if ok_png else "png FAILED", "ico" if ok_ico else "ico FAILED")


def main():
    make_icons()
    if "--icons-only" in sys.argv:
        return 0
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
           "--distpath", os.path.join(ROOT, "dist"), "--workpath", os.path.join(ROOT, "build"),
           os.path.join(ROOT, "installer", "abyss.spec")]
    print(" ".join(cmd))
    code = subprocess.call(cmd, cwd=ROOT)
    if code == 0:
        print("\nBuilt:", os.path.join(ROOT, "dist", "Abyss", "Abyss.exe"))
    return code


if __name__ == "__main__":
    sys.exit(main())
