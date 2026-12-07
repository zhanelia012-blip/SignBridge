"""Offline voice worker. Audio crosses the process pipe in memory."""

from __future__ import annotations

import io
import json
import re
import sys
import wave
from pathlib import Path


MODEL_DIR = Path(__file__).resolve().parents[1] / "src" / "assets" / "models" / "speech"
VOSK_MODELS = {"kk": "vosk-model-small-kz-0.42", "ru": "vosk-model-small-ru-0.22"}


def suggested_name(text: str) -> str:
    text = text.strip(" .,!?:;–")
    prefix = r"^(?:(?:(?:менің|менин)\s+)?(?:атым|есімім)|меня\s+зовут|мо[её]\s+имя)\b[\s,:–-]*"
    text = re.sub(prefix, "", text, flags=re.I)
    introduction = re.fullmatch(r"мен\s+([\w-]+?)(?:мын|мін|бын|бін|пын|пін)", text, flags=re.I)
    return (introduction.group(1) if introduction else text).title()


def mono_pcm(raw: bytes, channels: int, sample_format: str) -> bytes:
    import numpy as np

    types = {"Int16": "<i2", "Int32": "<i4", "Float": "<f4", "UInt8": "u1"}
    dtype = np.dtype(types[sample_format])
    frames = len(raw) // (channels * dtype.itemsize)
    audio = np.frombuffer(raw, dtype=dtype, count=frames * channels)
    if channels == 1 and sample_format == "Int16":
        return audio.tobytes()
    audio = audio.reshape(frames, channels).mean(axis=1)
    if sample_format == "Float":
        audio *= 32768
    elif sample_format == "Int32":
        audio /= 65536
    elif sample_format == "UInt8":
        audio = (audio - 128) * 256
    return audio.clip(-32768, 32767).astype("<i2").tobytes()


def transcribe(raw: bytes, language: str, rate: int, channels: int, sample_format: str, *, phone=False) -> str:
    from vosk import KaldiRecognizer, Model, SetLogLevel

    SetLogLevel(-1)
    path = MODEL_DIR / VOSK_MODELS[language]
    if not (path / "am" / "final.mdl").is_file():
        raise FileNotFoundError(path)
    model = Model(str(path))
    if phone:
        from .phone_numbers import phone_vocabulary

        words = [word for word in phone_vocabulary(language) if model.vosk_model_find_word(word) >= 0]
        recognizer = KaldiRecognizer(model, rate, json.dumps(words, ensure_ascii=False))
    else:
        recognizer = KaldiRecognizer(model, rate)
    pcm = mono_pcm(raw, channels, sample_format)
    parts = []
    for offset in range(0, len(pcm), 8000):
        if recognizer.AcceptWaveform(pcm[offset:offset + 8000]):
            parts.append(json.loads(recognizer.Result()).get("text", ""))
    parts.append(json.loads(recognizer.FinalResult()).get("text", ""))
    return " ".join(part.strip() for part in parts if part.strip())


def synthesize(text: str) -> bytes:
    from piper import PiperVoice

    voice = PiperVoice.load(MODEL_DIR / "kk_KZ-iseke-x_low.onnx")
    audio = io.BytesIO()
    with wave.open(audio, "wb") as wav:
        voice.synthesize_wav(text, wav)
    return audio.getvalue()


def main() -> int:
    try:
        data = sys.stdin.buffer.read()
        if sys.argv[1] == "read":
            result = synthesize(data.decode("utf-8"))
        else:
            language, rate, channels, sample_format = sys.argv[2:]
            message = transcribe(data, language, int(rate), int(channels), sample_format, phone=sys.argv[1] == "listen-phone")
            result = message.encode("utf-8")
        sys.stdout.buffer.write(result)
        return 0
    except (ImportError, OSError) as error:
        print(type(error).__name__, file=sys.stderr)
        return 2
    except Exception as error:
        print(type(error).__name__, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
