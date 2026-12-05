import subprocess
from pathlib import Path

from google.cloud import speech
from google.oauth2 import service_account


def convert_to_wav(mp3_path: Path, wav_path: Path) -> None:
	command = [
		"ffmpeg",
		"-y",               # nadpisz plik wyjściowy bez pytania
		"-i", str(mp3_path),
		"-ac", "1",         # mono
		"-ar", "16000",     # 16 kHz (optymalne dla Speech-to-Text)
		str(wav_path),
	]
	subprocess.run(command, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def main():
	folder = Path(__file__).resolve().parent
	mp3_path = folder / "recording.mp3"
	wav_path = folder / "recording_temp.wav"
	output_path = folder / "transkrypcja.txt"

	if not mp3_path.exists():
		raise FileNotFoundError(f"Nie znaleziono pliku: {mp3_path}")

	print("Konwertowanie MP3 do WAV...")
	convert_to_wav(mp3_path, wav_path)

	try:
		credentials = service_account.Credentials.from_service_account_file(
			str(folder / "key.json")
		)
		client = speech.SpeechClient(credentials=credentials)

		audio = speech.RecognitionAudio(content=wav_path.read_bytes())
		config = speech.RecognitionConfig(
			language_code="pl-PL",
			enable_automatic_punctuation=True,
			model="latest_long",
		)

		print("Wysyłanie do Google Speech-to-Text...")
		operation = client.long_running_recognize(config=config, audio=audio)
		response = operation.result(timeout=3600)

		print(f"Odebrano segmentów: {len(response.results)}")
		transcript = "\n".join(
			result.alternatives[0].transcript
			for result in response.results
			if result.alternatives
		)

		output_path.write_text(transcript, encoding="utf-8")
		print(f"Transkrypcja zapisana w: {output_path}")
	finally:
		if wav_path.exists():
			wav_path.unlink()


if __name__ == "__main__":
	main()