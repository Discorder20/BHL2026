import argparse
import json
import os
import shutil
import subprocess
import sys
import warnings
import wave
from pathlib import Path

warnings.filterwarnings("ignore", category=FutureWarning)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

from google.cloud import speech
from google.oauth2 import service_account


def emit_status(message: str, json_mode: bool) -> None:
    if json_mode:
        print(f"STATUS:{message}", file=sys.stderr, flush=True)
    else:
        print(message, flush=True)


def is_valid_linear16_wav(path: Path) -> bool:
    if path.suffix.lower() != ".wav":
        return False
    try:
        with wave.open(str(path), "rb") as wf:
            return (
                wf.getnchannels() == 1
                and wf.getsampwidth() == 2
                and wf.getframerate() == 16000
                and wf.getcomptype() == "NONE"
            )
    except Exception:
        return False


def convert_to_wav(input_path: Path, wav_path: Path) -> None:
    command = [
        "ffmpeg",
        "-y",
        "-i",
        str(input_path),
        "-ac",
        "1",
        "-ar",
        "16000",
        "-sample_fmt",
        "s16",
        str(wav_path),
    ]
    result = subprocess.run(
        command,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    if result.returncode != 0:
        err_text = result.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"Błąd konwersji ffmpeg: {err_text or result.returncode}")


def transcribe_file(
    input_path: Path,
    output_path: Path,
    key_path: Path,
    language_code: str = "pl-PL",
    json_mode: bool = False,
) -> dict:
    if not input_path.exists():
        raise FileNotFoundError(f"Nie znaleziono pliku audio: {input_path}")

    if not key_path.exists():
        raise FileNotFoundError(f"Nie znaleziono pliku klucza: {key_path}")

    use_temp_wav = not is_valid_linear16_wav(input_path)
    wav_path = (
        input_path.parent / f"{input_path.stem}_temp_{os.getpid()}.wav"
        if use_temp_wav
        else input_path
    )

    if use_temp_wav:
        emit_status("Konwertowanie nagrania do WAV (16 kHz, mono)...", json_mode)
        convert_to_wav(input_path, wav_path)

    try:
        audio_bytes = wav_path.read_bytes()
        if len(audio_bytes) <= 44:
            transcript = ""
            segments = 0
        else:
            credentials = service_account.Credentials.from_service_account_file(
                str(key_path)
            )
            client = speech.SpeechClient(credentials=credentials)

            audio = speech.RecognitionAudio(content=audio_bytes)
            config = speech.RecognitionConfig(
                encoding=speech.RecognitionConfig.AudioEncoding.LINEAR16,
                sample_rate_hertz=16000,
                language_code=language_code,
                enable_automatic_punctuation=True,
                model="latest_long",
            )

            emit_status("Wysyłanie do Google Speech-to-Text...", json_mode)
            operation = client.long_running_recognize(config=config, audio=audio)
            response = operation.result(timeout=3600)

            segments = len(response.results)
            emit_status(f"Odebrano segmentów: {segments}", json_mode)
            transcript = "\n".join(
                result.alternatives[0].transcript.strip()
                for result in response.results
                if result.alternatives and result.alternatives[0].transcript.strip()
            )

        output_path.write_text(transcript, encoding="utf-8")
        emit_status(f"Transkrypcja zapisana w: {output_path}", json_mode)

        return {
            "ok": True,
            "transcript": transcript,
            "segments": segments,
            "outputPath": str(output_path),
            "language": language_code,
        }
    finally:
        if use_temp_wav and wav_path.exists():
            wav_path.unlink()


def check_environment(folder: Path, key_path: Path) -> dict:
    return {
        "ok": key_path.exists(),
        "pythonExecutable": sys.executable,
        "keyExists": key_path.exists(),
        "keyPath": str(key_path),
        "ffmpegAvailable": shutil.which("ffmpeg") is not None,
        "googleSpeechAvailable": True,
    }


def main() -> None:
    folder = Path(__file__).resolve().parent

    parser = argparse.ArgumentParser(
        description="Transkrypcja audio za pomocą Google Cloud Speech-to-Text"
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=folder / "recording.mp3",
        help="Ścieżka do pliku wejściowego audio (domyślnie recording.mp3)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=folder / "transkrypcja.txt",
        help="Ścieżka do pliku wynikowego (domyślnie transkrypcja.txt)",
    )
    parser.add_argument(
        "--key",
        type=Path,
        default=folder / "key.json",
        help="Ścieżka do pliku klucza Google Service Account (domyślnie key.json)",
    )
    parser.add_argument(
        "--language",
        type=str,
        default="pl-PL",
        help="Kod języka BCP-47 (domyślnie pl-PL)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Zwróć wynik w formacie JSON na stdout",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Sprawdź konfigurację środowiska (Python, ffmpeg, key.json)",
    )

    args = parser.parse_args()

    if args.check:
        report = check_environment(folder, args.key)
        print(json.dumps(report, ensure_ascii=False))
        return

    try:
        result = transcribe_file(
            input_path=args.input,
            output_path=args.output,
            key_path=args.key,
            language_code=args.language,
            json_mode=args.json,
        )
        if args.json:
            print(json.dumps(result, ensure_ascii=False))
    except Exception as exc:
        if args.json:
            print(
                json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False),
                flush=True,
            )
            sys.exit(1)
        raise


if __name__ == "__main__":
    main()
