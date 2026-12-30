# STT service — Whisper.cpp CPU inference (compatible with faster-whisper API)
#
# Accepts POST /transcribe with multipart "audio" field, calls whisper-cli,
# returns {"text": "..."} — drop-in replacement for faster-whisper stt-service.
#
# Runs whisper-cli as a subprocess per request. For production, consider
# whisper-server (persistent model in memory) for lower latency.

# Auth: when VOICE_API_TOKEN is set, /transcribe requires `Authorization: Bearer <token>`.
# Unset = open inside the cluster/host only.

import hmac
import json
import os
import subprocess
import tempfile
from pathlib import Path

import uvicorn
from fastapi import FastAPI, File, HTTPException, Request, UploadFile

app = FastAPI(title="stt-service-whispercpp", version="1.1.0")

MODEL_PATH = os.environ.get("WHISPER_MODEL", "/app/models/ggml-tiny.bin")
WHISPER_SERVER = os.environ.get("WHISPER_SERVER", "/usr/local/bin/whisper-server")
WHISPER_THREADS = os.environ.get("WHISPER_THREADS", "4")
API_TOKEN = os.environ.get("VOICE_API_TOKEN", "")
MAX_AUDIO_BYTES = int(os.environ.get("MAX_AUDIO_BYTES", str(20 * 1024 * 1024)))


def authorized(header, token=None):
    """Pure. True when no token is configured, or the bearer token matches."""
    token = API_TOKEN if token is None else token
    if not token:
        return True
    scheme, _, given = (header or "").partition(" ")
    return scheme.lower() == "bearer" and hmac.compare_digest(given.strip(), token)


def safe_suffix(filename):
    """Pure. A short alphanumeric extension for the temp file (never user path text)."""
    ext = Path(filename or "").suffix.lower()
    return ext if ext[1:].isalnum() and 1 < len(ext) <= 6 else ".wav"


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
    result = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=120)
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
async def transcribe(request: Request, audio: UploadFile = File(...)):
    if not authorized(request.headers.get("authorization")):
        raise HTTPException(status_code=401, detail="unauthorized")
    if not audio.filename:
        raise HTTPException(status_code=400, detail="no audio file")

    # Save upload to temp file
    suffix = safe_suffix(audio.filename)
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
