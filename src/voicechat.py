#!/usr/bin/env -S uv run --script --python 3.14.2
# /// script
# dependencies = [
#   "pyyaml", "rich", "pyaudio", "numpy", "requests", "torch", "silero_vad",
# ]
# ///

import os
import tempfile
import time
import wave
import asyncio
import numpy as np
import pyaudio
import requests
import torch
from silero_vad import load_silero_vad
from rich import print as rich_print
from TTS.api import TTS

from src.chat import chat_response, load_config

WHISPER_URL = "http://127.0.0.1:8081/inference"
SILENCE_THRESHOLD_SEC = 1.0  # seconds of silence to trigger transcription
SAMPLE_RATE = 16000  # Whisper requires 16kHz
FRAME_DURATION_MS = 30  # VAD frame size (10/20/30 ms)
CHUNK_SIZE = int(SAMPLE_RATE * FRAME_DURATION_MS / 1000)  # 480 samples @ 16kHz


vad_model = load_silero_vad()


def is_speech(frame_bytes, sample_rate=16000):
    audio = torch.from_numpy(
        np.frombuffer(frame_bytes, dtype=np.int16).astype(np.float32) / 32768.0
    )
    if len(audio) < 512:
        audio = torch.nn.functional.pad(audio, (0, 512 - len(audio)))
    return vad_model(audio, sample_rate).item() > 0.5


def save_wav(p, frames_list, filename):
    """Save raw PCM frames to WAV (16kHz mono)."""
    with wave.open(filename, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(p.get_sample_size(pyaudio.paInt16))
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(b"".join(frames_list))


def transcribe_german(audio_path):
    """Send audio to whisper.cpp server (force German)."""
    try:
        with open(audio_path, "rb") as f:
            files = {"file": ("audio.wav", f, "audio/wav")}
            data = {"language": "de"}  # ← Force German
            response = requests.post(WHISPER_URL, files=files, data=data)
            response.raise_for_status()
        return response.json().get("text", "").strip()
    except Exception as e:
        return f"⚠️ Whisper error: {e}"


async def get_response(history):
    config = load_config()
    messages = [
        {
            "role": "system",
            "content": (
                "Du redest deutsch, bist optimistisch, freundlich, hilfsbereit, klug und antwortest in sehr kurzen Sätzen."
                " Dein Gegenüber heisst Stina oder Hannes"
            ),
        },
        *(
            {
                "role": "user" if (i + len(history)) % 2 else "assistant",
                "content": m,
            }
            for i, m in enumerate(history)
        ),
    ]
    # for m in messages:
    #     print(m)
    full_answer = ""
    async for words in chat_response(
        config,
        messages,
    ):
        full_answer += words
        print(words, end="", flush=True)
    print()
    return full_answer


async def run_voice_chat():
    history = []

    p = pyaudio.PyAudio()
    stream = p.open(
        format=pyaudio.paInt16,
        channels=1,
        rate=SAMPLE_RATE,
        input=True,
        frames_per_buffer=CHUNK_SIZE,
    )
    # Initialize TTS (German voice model)
    tts = TTS(model_name="tts_models/de/thorsten/vits")

    ostream = p.open(
        format=pyaudio.paInt16,
        channels=1,
        rate=tts.synthesizer.output_sample_rate,
        output=True
    )    
    #tts = TTS(model_name="tts_models/en/vctk/vits")
    # tts = TTS(model_name="tts_models/de/thorsten/tacotron2-DDC", progress_bar=False)#.to(device)
    # from ttspico import TtsEngine
    # engine = TtsEngine('de-DE')
    # print(engine.rate)

    # ostream = p.open(
    #     format=pyaudio.paInt16,  # PCM format
    #     channels=1,              # Mono channel
    #     rate=SAMPLE_RATE,
    #     output=True
    # )

    frames = []
    silence_start = None
    is_speaking = False
    print(
        f"✅ Listening... Speak, then pause for {SILENCE_THRESHOLD_SEC} seconds to trigger transcription."
    )
    print("   (Press Ctrl+C to exit)")
    while True:
        if is_speech(
            frame := stream.read(CHUNK_SIZE, exception_on_overflow=False)
        ):
            if not is_speaking:
                print("speech detected...")
                is_speaking = True
                silence_start = None
            frames.append(frame)
        else:
            if is_speaking:
                print("silence started...")
                is_speaking = False
                silence_start = time.time()

            # frames.append(frame)

            if (silence_start and (time.time() - silence_start) >= SILENCE_THRESHOLD_SEC):
                print(f"silence for {SILENCE_THRESHOLD_SEC}s — triggering transcription...")

                with tempfile.NamedTemporaryFile(suffix=".wav", delete=True) as tmp:
                    print(f"save {len(frames)} to {tmp.name}")
                    save_wav(p, frames, tmp.name)
                    transcript = transcribe_german(tmp.name)
                    rich_print(f"\n[bold green italic]{transcript}[/]\n")
                    history.append(transcript)
                    history.append(response:=await get_response(history))
                    #ostream.write(engine.speak(response.replace("*", "")))
                    # Split long text into smaller chunks
                    text_chunks = [response]

                    for chunk in text_chunks:
                        # Generate speech for the chunk
                        wav = tts.tts(chunk)
                        
                        # Convert list to numpy array (if it's a list) and scale to int16
                        wav_np = np.array(wav)  # Convert list to numpy array
                        wav_np = np.clip(wav_np, -1.0, 1.0)  # Clip values to valid range [-1.0, 1.0]
                        wav_int16 = (wav_np * 32767).astype(np.int16)  # Convert to int16

                        # Play the speech immediately
                        ostream.write(wav_int16.tobytes())


                frames = []
                silence_start = None

def main():


    asyncio.run(run_voice_chat())

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n🛑 Stopped.")
    finally:
        stream.stop_stream()
        stream.close()
        p.terminate()
