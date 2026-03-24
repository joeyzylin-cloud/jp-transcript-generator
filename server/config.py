"""Configuration for the Japanese Transcript Generator server."""

import os
from pathlib import Path

# Server
HOST = "127.0.0.1"
PORT = 8000

# Paths
BASE_DIR = Path(__file__).parent
AUDIO_DIR = BASE_DIR / "audio_cache"
VTT_DIR = BASE_DIR / "vtt_cache"
DB_PATH = BASE_DIR / "tasks.db"

AUDIO_DIR.mkdir(exist_ok=True)
VTT_DIR.mkdir(exist_ok=True)

# Whisper
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "medium")
WHISPER_LANGUAGE = "ja"
WHISPER_DEVICE = os.getenv("WHISPER_DEVICE", "cuda")
WHISPER_COMPUTE_TYPE = os.getenv("WHISPER_COMPUTE_TYPE", "int8_float16")

# Audio processing
SEGMENT_DURATION_MS = 10 * 60 * 1000  # 10 minutes in milliseconds
SILENCE_THRESH_DB = -40
MIN_SILENCE_LEN_MS = 500

# Subtitle constraints
MIN_SUBTITLE_DURATION = 1.5  # seconds
MAX_SUBTITLE_DURATION = 7.0  # seconds

# ffmpeg — auto-detect common install locations
def _find_ffmpeg_dir():
    """Search common ffmpeg install paths on Windows."""
    custom = os.getenv("FFMPEG_DIR")
    if custom:
        return custom

    import shutil
    if shutil.which("ffmpeg"):
        return ""  # already in PATH

    # Common Windows locations
    candidates = []
    winget_base = os.path.expanduser(
        "~/AppData/Local/Microsoft/WinGet/Packages"
    )
    if os.path.isdir(winget_base):
        for d in os.listdir(winget_base):
            if "FFmpeg" in d or "ffmpeg" in d:
                pkg = os.path.join(winget_base, d)
                for root, dirs, files in os.walk(pkg):
                    if "ffmpeg.exe" in files:
                        candidates.append(root)
                        break

    # Also check Program Files
    for pf in [os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", "")]:
        if pf:
            p = os.path.join(pf, "ffmpeg", "bin")
            if os.path.isdir(p):
                candidates.append(p)

    return candidates[0] if candidates else ""

FFMPEG_DIR = _find_ffmpeg_dir()

# deno (required by yt-dlp for YouTube JS extraction)
DENO_DIR = os.path.expanduser("~/.deno/bin")

# CUDA libraries (nvidia pip packages store DLLs in their own bin dirs)
def _find_cuda_lib_dirs():
    """Find CUDA DLL directories from pip-installed nvidia packages."""
    dirs = []
    try:
        import nvidia.cublas
        for p in nvidia.cublas.__path__:
            cublas_bin = os.path.join(p, "bin")
            if os.path.isdir(cublas_bin):
                dirs.append(cublas_bin)
    except (ImportError, AttributeError):
        pass
    try:
        import nvidia.cudnn
        for p in nvidia.cudnn.__path__:
            cudnn_bin = os.path.join(p, "bin")
            if os.path.isdir(cudnn_bin):
                dirs.append(cudnn_bin)
    except (ImportError, AttributeError):
        pass
    return dirs

CUDA_LIB_DIRS = _find_cuda_lib_dirs()

# Ensure ffmpeg, deno, and CUDA libs are in PATH at runtime
for _dir in [FFMPEG_DIR, DENO_DIR] + CUDA_LIB_DIRS:
    if _dir and os.path.isdir(_dir) and _dir not in os.environ.get("PATH", ""):
        os.environ["PATH"] = _dir + os.pathsep + os.environ.get("PATH", "")

# yt-dlp
YTDLP_FORMAT = "bestaudio/best"
