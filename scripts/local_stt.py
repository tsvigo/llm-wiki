"""Локальный Whisper API для Telegram. Использует готовое окружение Voicebox."""

import os
from pathlib import Path
import tempfile

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "telegram/state"
WORK = STATE / "stt-work"
WORK.mkdir(mode=0o700, parents=True, exist_ok=True)
tempfile.tempdir = str(WORK)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"

import asyncio
from contextlib import asynccontextmanager
import hmac
import logging
import subprocess

import numpy as np
import torch
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from transformers import WhisperForConditionalGeneration, WhisperProcessor, pipeline
import uvicorn

MAX_BYTES = 20 * 1024 * 1024
MAX_SECONDS = 120
SAMPLE_RATE = 16000
logger = logging.getLogger("local-stt")
lock = asyncio.Lock()
recognizer = None


def read_key():
    for line in (STATE / ".env").read_text().splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip() == "STT_API_KEY":
            return value.strip().strip("\"'")
    raise RuntimeError("Не задан локальный ключ STT_API_KEY")


API_KEY = read_key()
if not API_KEY:
    raise RuntimeError("Пустой локальный ключ STT_API_KEY")


def load_model():
    torch.set_num_threads(4)
    cache = Path("/home/v/.cache/huggingface/hub/models--openai--whisper-base")
    revision = (cache / "refs/main").read_text().strip()
    if not revision or "/" in revision or ".." in revision:
        raise RuntimeError("Неожиданная ревизия локальной модели")
    model_path = cache / "snapshots" / revision
    processor = WhisperProcessor.from_pretrained(model_path, local_files_only=True)
    model = WhisperForConditionalGeneration.from_pretrained(model_path, local_files_only=True)
    model.eval()
    return pipeline(
        "automatic-speech-recognition", model=model,
        tokenizer=processor.tokenizer, feature_extractor=processor.feature_extractor,
        device=-1, chunk_length_s=30,
    )


@asynccontextmanager
async def lifespan(app):
    global recognizer
    recognizer = await asyncio.to_thread(load_model)
    yield
    recognizer = None


app = FastAPI(title="LLM Wiki local STT", lifespan=lifespan)


@app.middleware("http")
async def protect(request, call_next):
    if request.url.path != "/health":
        provided = request.headers.get("authorization", "")
        if not hmac.compare_digest(provided, "Bearer " + API_KEY):
            return JSONResponse({"detail": "Неверный локальный ключ"}, status_code=401)
    if request.method == "POST":
        try:
            size = int(request.headers.get("content-length", "0"))
        except ValueError:
            return JSONResponse({"detail": "Неверный Content-Length"}, status_code=400)
        if size <= 0 or size > MAX_BYTES + 1024 * 1024:
            return JSONResponse({"detail": "Недопустимый размер запроса"}, status_code=413)
    return await call_next(request)


@app.get("/health")
async def health():
    return {"ready": recognizer is not None, "model": "openai/whisper-base", "device": "cpu"}


def transcribe(data, language):
    try:
        decoded = subprocess.run(
            ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-i", "pipe:0",
             "-t", str(MAX_SECONDS + 1), "-f", "f32le", "-acodec", "pcm_f32le",
             "-ac", "1", "-ar", str(SAMPLE_RATE), "pipe:1"],
            input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20,
        )
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(400, "Не удалось декодировать аудио вовремя") from exc
    if decoded.returncode or not decoded.stdout:
        raise HTTPException(400, "Аудиофайл не распознан декодером")
    audio = np.frombuffer(decoded.stdout, dtype=np.float32).copy()
    if audio.size > MAX_SECONDS * SAMPLE_RATE:
        raise HTTPException(413, "Для этого сервиса аудио должно быть не длиннее двух минут")
    if not np.isfinite(audio).all():
        raise HTTPException(400, "Некорректные аудиоданные")
    if np.max(np.abs(audio), initial=0) < 0.0001:
        return ""
    with torch.inference_mode():
        result = recognizer(
            {"raw": audio, "sampling_rate": SAMPLE_RATE},
            generate_kwargs={"task": "transcribe", "language": language, "do_sample": False},
        )
    return result["text"].strip()


@app.post("/v1/audio/transcriptions")
async def audio_transcriptions(
    file: UploadFile = File(...), model: str = Form("whisper-base"),
    language: str = Form("ru"), response_format: str = Form("json"),
):
    try:
        if response_format != "json":
            raise HTTPException(400, "Поддерживается только JSON")
        if model not in ("whisper-base", "openai/whisper-base", "whisper-1"):
            raise HTTPException(400, "Доступна только локальная whisper-base")
        if language not in ("ru", "en", "uk"):
            raise HTTPException(400, "Поддерживаемые коды языка: ru, en, uk")
        data = await file.read(MAX_BYTES + 1)
        if not data or len(data) > MAX_BYTES:
            raise HTTPException(413, "Пустой файл или файл больше 20 МиБ")
        if lock.locked():
            raise HTTPException(429, "Распознавание уже выполняется, повтори позднее")
        async with lock:
            try:
                text = await asyncio.to_thread(transcribe, data, language)
            except HTTPException:
                raise
            except Exception as exc:
                logger.exception("Ошибка локального распознавания")
                raise HTTPException(500, "Ошибка локального распознавания; подробности в локальном журнале") from exc
        return {"text": text}
    finally:
        await file.close()


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=18747, access_log=False, log_level="warning")
