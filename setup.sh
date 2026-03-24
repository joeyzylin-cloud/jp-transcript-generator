#!/bin/bash
echo "============================================"
echo " JP Transcript Generator - Setup"
echo "============================================"
echo

# Check Python
if ! command -v python3 &> /dev/null; then
    echo "[ERROR] Python 3 not found. Install Python 3.10+"
    exit 1
fi
echo "[OK] Python found: $(python3 --version)"

# Check ffmpeg
if ! command -v ffmpeg &> /dev/null; then
    echo "[WARN] ffmpeg not found. Installing..."
    if command -v brew &> /dev/null; then
        brew install ffmpeg
    elif command -v apt-get &> /dev/null; then
        sudo apt-get update && sudo apt-get install -y ffmpeg
    else
        echo "[ERROR] Please install ffmpeg manually: https://ffmpeg.org/download.html"
        exit 1
    fi
fi
echo "[OK] ffmpeg found"

# Install Python dependencies
echo
echo "[INFO] Installing Python dependencies..."
cd "$(dirname "$0")/server"
pip3 install -r requirements.txt
echo "[OK] Dependencies installed"

echo
echo "============================================"
echo " Setup complete!"
echo "============================================"
echo
echo " To start the server:"
echo "   cd server && python3 main.py"
echo
echo " Then load the Chrome extension:"
echo "   1. Open chrome://extensions/"
echo "   2. Enable Developer mode"
echo "   3. Load unpacked -> select 'extension' folder"
