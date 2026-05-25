#!/usr/bin/env python3
"""
Douggie Pi — Wake word listener + RunPod voice chat client
Wake word: "douggie" (Vosk grammar-based keyword spotting)
Flow: listen → hear "douggie" → play douggiewake.wav → voice chat session with RunPod
"""
import os
import sys
import time
import base64
import io
import wave
import json

import numpy as np
import pyaudio
import pygame
import requests
import webrtcvad
from vosk import Model as VoskModel, KaldiRecognizer

# ── Config ────────────────────────────────────────────────────────────────────
RUNPOD_ENDPOINT   = os.getenv("RUNPOD_ENDPOINT", "https://api.runpod.ai/v2/ENDPOINT_ID/runsync")
RUNPOD_API_KEY    = os.getenv("RUNPOD_API_KEY", "")  # set via env or .env file
WAKE_WAV          = "/douggiewake.wav"
VOSK_MODEL_PATH   = "vosk-model-small-en-us-0.15"
SAMPLE_RATE       = 16000
CHUNK             = 320         # 20ms frames — webrtcvad requirement
VAD_MODE          = 2           # 0 (lenient) – 3 (aggressive)
SILENCE_LIMIT     = 1.5         # seconds of silence to end an utterance
SESSION_TIMEOUT   = 30          # seconds of no speech before session ends
MAX_RUNPOD_WAIT   = 120         # seconds to wait for RunPod response

# ── Initialise ────────────────────────────────────────────────────────────────
pygame.mixer.init(frequency=24000)
pa  = pyaudio.PyAudio()
vad = webrtcvad.Vad(VAD_MODE)

print("Loading Vosk model…")
if not os.path.isdir(VOSK_MODEL_PATH):
    sys.exit(f"Vosk model not found at '{VOSK_MODEL_PATH}'. Run setup.sh first.")
vosk_model   = VoskModel(VOSK_MODEL_PATH)
wakeword_rec = KaldiRecognizer(vosk_model, SAMPLE_RATE)
# Narrow grammar so Vosk only listens for these words (faster + fewer false positives)
wakeword_rec.SetGrammar(json.dumps(["douggie", "dougie", "doggy", "[unk]"]))

# ── Audio helpers ─────────────────────────────────────────────────────────────
def _open_mic() -> pyaudio.Stream:
    return pa.open(
        format=pyaudio.paInt16, channels=1,
        rate=SAMPLE_RATE, input=True,
        frames_per_buffer=CHUNK,
    )

def play_wav(path: str) -> None:
    pygame.mixer.music.load(path)
    pygame.mixer.music.play()
    while pygame.mixer.music.get_busy():
        time.sleep(0.05)

def play_wav_bytes(data: bytes) -> None:
    pygame.mixer.music.load(io.BytesIO(data), "wav")
    pygame.mixer.music.play()
    while pygame.mixer.music.get_busy():
        time.sleep(0.05)

def record_utterance(stream: pyaudio.Stream) -> bytes | None:
    """
    Record from `stream` until SILENCE_LIMIT seconds of silence after speech starts.
    Returns WAV bytes, or None if SESSION_TIMEOUT elapses without any speech.
    """
    frames: list[bytes] = []
    silent_chunks  = 0
    speech_started = False
    pre_chunks     = 0

    max_silent     = int(SILENCE_LIMIT    * SAMPLE_RATE / CHUNK)
    max_pre        = int(SESSION_TIMEOUT  * SAMPLE_RATE / CHUNK)

    while True:
        data       = stream.read(CHUNK, exception_on_overflow=False)
        is_speech  = vad.is_speech(data, SAMPLE_RATE)

        if not speech_started:
            if is_speech:
                speech_started = True
                frames.append(data)
            else:
                pre_chunks += 1
                if pre_chunks > max_pre:
                    return None  # timed out waiting for speech
            continue

        frames.append(data)
        if is_speech:
            silent_chunks = 0
        else:
            silent_chunks += 1
            if silent_chunks >= max_silent:
                break

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(b"".join(frames))
    return buf.getvalue()

# ── RunPod ────────────────────────────────────────────────────────────────────
def query_runpod(audio_bytes: bytes) -> dict:
    resp = requests.post(
        RUNPOD_ENDPOINT,
        headers={
            "Authorization": f"Bearer {RUNPOD_API_KEY}",
            "Content-Type": "application/json",
        },
        json={"input": {"audio_base64": base64.b64encode(audio_bytes).decode()}},
        timeout=MAX_RUNPOD_WAIT,
    )
    resp.raise_for_status()
    return resp.json().get("output", {})

# ── Wake word detection ───────────────────────────────────────────────────────
def listen_for_wakeword() -> None:
    print("Waiting for wake word 'Douggie'…")
    stream = _open_mic()
    try:
        while True:
            data = stream.read(CHUNK, exception_on_overflow=False)
            if wakeword_rec.AcceptWaveform(data):
                text = json.loads(wakeword_rec.Result()).get("text", "")
                if any(w in text for w in ("douggie", "dougie", "doggy")):
                    print(f"Wake word detected: '{text}'")
                    return
    finally:
        stream.stop_stream()
        stream.close()

# ── Voice chat session ────────────────────────────────────────────────────────
STOP_WORDS = {"goodbye", "bye", "stop", "exit", "quit", "end session"}

def voice_session() -> None:
    print("Session open — speak now.")
    stream = _open_mic()
    try:
        while True:
            audio_bytes = record_utterance(stream)
            if audio_bytes is None:
                print("Session timed out (no speech).")
                break

            print("→ Sending to RunPod…")
            try:
                result = query_runpod(audio_bytes)
            except requests.RequestException as exc:
                print(f"RunPod request failed: {exc}")
                break

            if "error" in result:
                print(f"RunPod error: {result['error']}")
                break

            transcript = result.get("transcript", "")
            response   = result.get("response_text", "")
            print(f"You:     {transcript}")
            print(f"Douggie: {response}")

            audio_b64 = result.get("audio_base64")
            if audio_b64:
                play_wav_bytes(base64.b64decode(audio_b64))

            if any(w in transcript.lower() for w in STOP_WORDS):
                print("Session ended by user.")
                break
    finally:
        stream.stop_stream()
        stream.close()

# ── Entry point ───────────────────────────────────────────────────────────────
def main() -> None:
    print("Douggie Pi — Voice Agent")
    print(f"Endpoint: {RUNPOD_ENDPOINT}")
    while True:
        listen_for_wakeword()
        play_wav(WAKE_WAV)   # plays while RunPod worker cold-starts
        voice_session()

if __name__ == "__main__":
    main()
