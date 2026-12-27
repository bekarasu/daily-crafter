"""Builds DailyCrafter.exe, a single file that runs without Python: py build.py

PyInstaller gets an environment of its own in .build, with the package versions this Python uses,
so the exe contains exactly what the tests ran with and nothing else.
"""
import os
import re
import subprocess
import sys
import venv
from importlib.metadata import version
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORK = ROOT / ".build"
PYTHON = WORK / "venv" / "Scripts" / "python.exe"
NAME = "DailyCrafter"


def main():
    if not PYTHON.exists():
        venv.create(WORK / "venv", with_pip=True)
    names = [re.split(r"[<>=]", line)[0].strip() for line in (ROOT / "requirements.txt").read_text().split()]
    subprocess.run([PYTHON, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                    "pyinstaller==6.22.3", *(f"{name}=={version(name)}" for name in names)], check=True)
    subprocess.run([PYTHON, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN",
                    "--onefile", "--windowed", "--name", NAME,
                    "--distpath", ROOT, "--workpath", WORK / "work", "--specpath", WORK,
                    "--add-data", f"{ROOT / 'routes'}{os.pathsep}routes",
                    "--add-data", f"{ROOT / 'addon'}{os.pathsep}addon",
                    "--hidden-import", "pynput.keyboard._win32", "--hidden-import", "pynput.mouse._win32",
                    ROOT / "run.py"], check=True)
    exe = ROOT / f"{NAME}.exe"
    print(f"{exe}  {exe.stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    sys.exit(main())
