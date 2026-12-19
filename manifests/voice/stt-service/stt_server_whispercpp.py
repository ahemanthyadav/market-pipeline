# STT service — Whisper.cpp CPU inference (compatible with faster-whisper API)
#
# Accepts POST /transcribe with multipart "audio" field, calls whisper-cli,
# returns {"text": "..."} — drop-in replacement for faster-whisper stt-service.
#
# Runs whisper-cli as a subprocess per request. For production, consider
# whisper-server (persistent model in memory) for lower latency.

import base64
import json
import os
import subprocess
import tempfile
import wave
from pathlib import Path

import uvicorn
from fastapi import FastAPI, File, HTTPException, UploadFile

app = FastAPI(title="stt-service-whispercpp", version="1.0.0")

MODEL_PATH = os.environ.get("WHISPER_MODEL", "/app/models/ggml-tiny.bin")
WHISPER_SERVER = os.environ.get("WHISPER_SERVER", "/usr/local/bin/whisper-server")
WHISPER_THREADS = os.environ.get("WHISPER_THREADS", "4")
MAX_AUDIO_BYTES = int(os.environ.get("MAX_AUDIO_BYTES", str(20 * 1024 * 1024)))


def transcribe_audio(audio_path: str) -> str:
    """Run whisper-cli on the audio file and return transcribed text."""
    cmd = [
        WHISPER_SERVER,
        "-m", MODEL_PATH,
        "-f", audio_path,
        "-t", WHISPER_THREADS,
        "-nt",  # no timestamps
        "-of", "/dev/stdout",  # output to stdout
        "-oj",  # output JSON
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        raise HTTPException(status_code=500, detail=f"whisper-cli failed: {result.stderr}")
    # whisper-cli -oj outputs JSON like {"text": "...", ...}
    try:
        data = json.loads(result.stdout)
        return data.get("text", "").strip()
    except json.JSONDecodeError:
        # Fallback: parse plain text output
        return result.stdout.strip()


@app.get("/healthz")
def healthz():
    return {"status": "ok", "engine": "whisper.cpp-cpu", "model": MODEL_PATH}


@app.post("/transcribe")
async def transcribe(audio: UploadFile = File(...)):
    if not audio.filename:
        raise HTTPException(status_code=400, detail="no audio file")

    # Save upload to temp file
    suffix = Path(audio.filename or "").suffix or ".wav"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp_path = tmp.name
        size = 0
        while True:
            chunk = await audio.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > MAX_AUDIO_BYTES:
                os.unlink(tmp_path)
                raise HTTPException(status_code=413, detail="audio too large")
            tmp.write(chunk)

    try:
        text = transcribe_audio(tmp_path)
    finally:
        os.unlink(tmp_path)

    return {"text": text, "language": "en"}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("WHISPER_PORT", "8000")))
