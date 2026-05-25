#!/usr/bin/env bash
# Run once on the Pi to install deps and download the Vosk model
set -e

echo "=== Installing system packages ==="
sudo apt-get update
sudo apt-get install -y python3-pip python3-venv portaudio19-dev libportaudio2 libsndfile1 wget unzip

echo "=== Installing Python deps ==="
pip3 install -r requirements.txt

echo "=== Downloading Vosk small English model ==="
if [ ! -d "vosk-model-small-en-us-0.15" ]; then
    wget -q --show-progress https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip
    unzip -q vosk-model-small-en-us-0.15.zip
    rm vosk-model-small-en-us-0.15.zip
    echo "Vosk model ready."
else
    echo "Vosk model already present, skipping."
fi

echo ""
echo "=== Setup complete ==="
echo "Set your RunPod endpoint before running:"
echo "  export RUNPOD_ENDPOINT=https://api.runpod.ai/v2/YOUR_ENDPOINT_ID/runsync"
echo "Then run:  python3 main.py"
