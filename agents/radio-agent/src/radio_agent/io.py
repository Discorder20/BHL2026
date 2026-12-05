"""Brzegi systemu: źródło audio (ffmpeg), STT (faster-whisper), TTS (edge-tts).
Ciężkie zależności importowane leniwie, żeby graf dało się zbudować i testować bez nich."""

import asyncio
import sys
import tempfile

SAMPLE_RATE = 16000


class AudioSource:
    """Czyta strumień/plik przez ffmpeg jako PCM 16 kHz mono; read() zwraca porcję ~chunk_seconds."""

    def __init__(self, url: str, chunk_seconds: int):
        self.url = url
        self.chunk_bytes = chunk_seconds * SAMPLE_RATE * 2
        self._proc: asyncio.subprocess.Process | None = None
        self._eof = False  # plik: po ostatniej porcji kolejne read() zwraca None, bez restartu ffmpeg
        self._is_file = not url.startswith(("http://", "https://", "rtmp", "icecast"))

    async def _start(self) -> None:
        cmd = ["ffmpeg", "-loglevel", "error"]
        if self._is_file:
            cmd += ["-re"]  # tempo rzeczywiste, symuluje radio z pliku
        else:
            cmd += [
                "-reconnect",
                "1",
                "-reconnect_streamed",
                "1",
                "-reconnect_delay_max",
                "5",
            ]
        cmd += ["-i", self.url, "-f", "s16le", "-ac", "1", "-ar", str(SAMPLE_RATE), "-"]
        self._proc = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.PIPE
        )

    async def close(self) -> None:
        """Zatrzymuje ffmpeg (przy /stop w ACP albo zamknięciu grafu)."""
        proc, self._proc = self._proc, None
        if proc and proc.returncode is None:
            proc.terminate()
            await proc.wait()

    async def read(self) -> bytes | None:
        """Bajty PCM albo None na końcu źródła (tylko plik; strumień łączy się ponownie)."""
        if self._eof:
            return None
        if self._proc is None:
            await self._start()
        assert self._proc and self._proc.stdout
        try:
            data = await self._proc.stdout.readexactly(self.chunk_bytes)
        except asyncio.IncompleteReadError as e:
            data = e.partial
            self._proc = None
            if self._is_file:
                self._eof = True
                return data or None
            # strumień zerwany: zwróć co jest, następny read() połączy ponownie
            if not data:
                await asyncio.sleep(2)
                return b""
        return data


class MicrophoneAudioSource:
    """Converts a browser WebM/Opus stream into the PCM chunks consumed by the graph."""

    def __init__(self, chunk_seconds: int):
        self.chunk_bytes = chunk_seconds * SAMPLE_RATE * 2
        self._proc: asyncio.subprocess.Process | None = None
        self._eof = False

    async def start(self) -> None:
        if self._proc is not None:
            return
        self._proc = await asyncio.create_subprocess_exec(
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "webm",
            "-i",
            "pipe:0",
            "-f",
            "s16le",
            "-ac",
            "1",
            "-ar",
            str(SAMPLE_RATE),
            "pipe:1",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )

    async def feed(self, chunk: bytes) -> None:
        proc = self._proc
        if proc is None or proc.stdin is None or self._eof:
            raise RuntimeError("Microphone audio input is not accepting data")
        proc.stdin.write(chunk)
        await proc.stdin.drain()

    async def finish(self) -> None:
        proc = self._proc
        if proc is None or proc.stdin is None or proc.stdin.is_closing():
            return
        proc.stdin.close()
        try:
            await proc.stdin.wait_closed()
        except (BrokenPipeError, ConnectionResetError):
            pass

    async def read(self) -> bytes | None:
        if self._eof:
            return None
        if self._proc is None:
            await self.start()
        assert self._proc and self._proc.stdout
        try:
            return await self._proc.stdout.readexactly(self.chunk_bytes)
        except asyncio.IncompleteReadError as error:
            self._eof = True
            returncode = await self._proc.wait()
            if returncode:
                raise RuntimeError(
                    f"ffmpeg could not decode microphone audio (exit {returncode})"
                ) from error
            return error.partial or None

    async def close(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None:
            return
        if proc.returncode is None:
            try:
                proc.terminate()
            except ProcessLookupError:
                pass
            await proc.wait()


def pcm_to_wav(pcm: bytes) -> bytes:
    import io
    import wave

    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(pcm)
    return buf.getvalue()


class ProxyTranscriber:
    """STT przez LiteLLM proxy (OpenAI-compatible /audio/transcriptions), np. alias `whisper`."""

    def __init__(self, base_url: str, api_key: str, model: str, language: str):
        from openai import OpenAI

        self.client = OpenAI(
            base_url=base_url, api_key=api_key, timeout=120, max_retries=2
        )
        self.model, self.language = model, language

    def transcribe(self, pcm: bytes) -> str:
        r = self.client.audio.transcriptions.create(
            model=self.model,
            file=("chunk.wav", pcm_to_wav(pcm), "audio/wav"),
            language=self.language,
        )
        return (r.text or "").strip()


class Transcriber:
    """Lokalny faster-whisper (opcja zapasowa, gdy nie ma proxy)."""

    def __init__(self, model_size: str, language: str):
        self.model_size, self.language, self._model = model_size, language, None

    def transcribe(self, pcm: bytes) -> str:
        if self._model is None:
            import numpy as np
            from faster_whisper import WhisperModel

            self._model = WhisperModel(self.model_size, compute_type="int8")
        audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        segments, _ = self._model.transcribe(
            audio,
            language=self.language,
            vad_filter=True,
            condition_on_previous_text=False,
        )
        return " ".join(s.text.strip() for s in segments).strip()


def _log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)  # stdout jest kanałem protokołu ACP


async def _run_quiet(*cmd: str, stdin: bytes | None = None) -> None:
    """Uruchamia proces bez zapisu na stdout (ACP) i czeka na koniec."""
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdin=asyncio.subprocess.PIPE
        if stdin is not None
        else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    await proc.communicate(stdin)


async def speak_edge_tts(text: str, voice: str) -> None:
    """Online: edge-tts + ffplay. Błędy TTS nie mogą zatrzymać nasłuchu."""
    try:
        import edge_tts

        with tempfile.NamedTemporaryFile(suffix=".mp3") as f:
            await edge_tts.Communicate(text, voice).save(f.name)
            await _run_quiet(
                "ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", f.name
            )
    except Exception as e:  # noqa: BLE001
        _log(f"[tts] pominięto: {e}")


async def speak_piper(text: str, model: str) -> None:
    """Offline: Piper (neuronowy, lokalny) -> wav -> ffplay."""
    try:
        with tempfile.NamedTemporaryFile(suffix=".wav") as f:
            await _run_quiet(
                "piper", "--model", model, "--output_file", f.name, stdin=text.encode()
            )
            await _run_quiet(
                "ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", f.name
            )
    except Exception as e:  # noqa: BLE001
        _log(f"[tts] pominięto: {e}")


async def speak_espeak(text: str, language: str) -> None:
    """Offline: espeak-ng (prosty, ale wszędzie i bez modeli)."""
    try:
        await _run_quiet("espeak-ng", "-v", language, text)
    except Exception as e:  # noqa: BLE001
        _log(f"[tts] pominięto: {e}")


def make_speaker(s):
    """Wybiera backend TTS wg ustawień (patrz offline.resolve_tts_backend)."""
    from radio_agent.offline import resolve_tts_backend

    backend = resolve_tts_backend(s)
    if backend == "edge":
        return lambda text: speak_edge_tts(text, s.tts_voice)
    if backend == "piper":
        return lambda text: speak_piper(text, s.piper_model)
    if backend == "espeak":
        return lambda text: speak_espeak(text, s.language)

    async def silent(text: str) -> None:
        _log(f"[tts:off] {text}")

    return silent
