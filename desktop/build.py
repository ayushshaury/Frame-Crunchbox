"""
Builds Frame_Crunchbox.exe. Needs Node, FFmpeg on PATH, and in the Python used to run it:
    pip install pyinstaller fastapi uvicorn pydantic-settings yt-dlp
"""
import os
import shutil
import subprocess
from pathlib import Path

import PyInstaller.__main__

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
WORK = Path(os.environ.get("BUILD_DIR", HERE / "build"))

subprocess.run(
    [shutil.which("npx"), "vite", "build", "--outDir", str(HERE / "dist"), "--emptyOutDir"],
    cwd=ROOT / "frontend", env={**os.environ, "VITE_API_URL": ""}, check=True)

args = [
    str(HERE / "frame_crunchbox.py"), "--name", "Frame_Crunchbox", "--onefile", "--windowed", "--noconfirm",
    "--icon", str(HERE / "icon.ico"), "--paths", str(ROOT / "backend"),
    "--hidden-import", "app.main", "--collect-submodules", "uvicorn", "--collect-submodules", "yt_dlp",
    "--add-data", f"{HERE / 'dist'}{os.pathsep}dist",
    "--distpath", str(WORK / "out"), "--workpath", str(WORK / "work"), "--specpath", str(WORK),
]
for tool in ("ffmpeg", "ffprobe"):
    args += ["--add-binary", f"{Path(shutil.which(tool)).resolve()}{os.pathsep}bin"]
PyInstaller.__main__.run(args)
print("Built", WORK / "out" / "Frame_Crunchbox.exe")
