"""v2.137: Whisper is given the lines as they are now and says where their words are heard (line_times), on a thread of its own."""
import threading
import time
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from . import line_times as lt
from .local_model import goes_first
from .range_transcribe import SAMPLE_RATE, read_clip
from .runtime import register_nvidia_dll_dirs


def place(model, tokenizer, samples, offset, lines):
    """{edit id: [(start, end, probability)]} of every word of these lines in this stretch, in recording time."""
    from faster_whisper.audio import pad_or_trim
    parts = [tokenizer.encode(" " + " ".join(str(s["text"]).split())) for s in lines]
    flat = [t for p in parts for t in p]
    if not flat or len(flat) > 400:   # Whisper has room for 448
        return {}
    features = model.feature_extractor(samples); frames = min(features.shape[-1], 3000)
    words = model.find_alignment(tokenizer, [flat], model.encode(pad_or_trim(features)), frames)[0]
    ends, total = [], 0
    for p in parts:
        total += len(p); ends.append(total)
    out, at, n = {}, 0, 0
    for w in words:
        while n < len(ends) - 1 and at >= ends[n]:
            n += 1
        if any(c.isalnum() for c in w["word"]):
            out.setdefault(lines[n]["_edit_id"], []).append((offset + float(w["start"]), offset + float(w["end"]), float(w["probability"])))
        at += len(w["tokens"])
    return out


class LineTimesWorker(QObject):
    progress = Signal(str)
    finished = Signal(object)   # {"found": {edit_id: ...line_times.sharpen}, "seconds"}
    failed = Signal(str)

    def __init__(self, recordings_dir, recording_id, audio_path, segments, model_size="large-v3", device="cuda", compute_type="int8_float16", language="en", placer=None):
        """segments: copies of the editor's lines. placer: samples, offset, lines -> words (tests)."""
        super().__init__()
        self.recordings_dir, self.recording_id, self.audio_path, self.segments = recordings_dir, recording_id, audio_path, segments
        self.model_size, self.device, self.compute_type, self.language, self.placer = model_size, device, compute_type, language, placer
        self._stop = threading.Event()

    def stop(self):
        self._stop.set()

    cancel = stop

    def _load(self):
        register_nvidia_dll_dirs()
        if self.device == "cuda":   # as in range_transcribe: asking also loads them
            from .runtime import cuda_runtime_status
            missing = [name for name, ok in cuda_runtime_status().items() if not ok]
            if missing:
                raise RuntimeError("Missing or unloadable CUDA libraries: " + ", ".join(missing) + ". Run INSTALL.bat, or choose CPU in Audio settings.")
        from faster_whisper import WhisperModel
        from faster_whisper.tokenizer import Tokenizer

        from .range_transcribe import run_language
        self.progress.emit(f"Loading Whisper {self.model_size}…")
        model = WhisperModel(self.model_size, device=self.device, compute_type=self.compute_type)
        tokenizer = Tokenizer(model.hf_tokenizer, model.model.is_multilingual, task="transcribe", language=run_language(self.language) or "en")
        return lambda samples, offset, lines: place(model, tokenizer, samples, offset, lines)

    @goes_first
    def run(self):
        started, placer = time.monotonic(), None
        try:
            from .media import normalise_audio
            wav = str(Path(self.recordings_dir) / "processed_audio" / f"{self.recording_id}.wav")
            wav = normalise_audio(self.audio_path, wav, self.progress.emit)
            todo, found = lt.windows(self.segments), {}
            placer = self.placer or self._load()
            for n, (a, b, lines, ask) in enumerate(todo, 1):
                if self._stop.is_set():
                    raise RuntimeError("Stopped.")
                if n % 5 == 1:
                    self.progress.emit(f"Listening for the words: {100 * n // len(todo)}%…")
                samples, offset = read_clip(wav, a, b)
                if len(samples) < SAMPLE_RATE // 2:
                    continue
                got = lt.sharpen(lines, placer(samples, offset, lines), lt.loud(samples), offset)
                found.update({k: v for k, v in got.items() if k in ask})
            self.finished.emit({"found": found, "seconds": round(time.monotonic() - started, 1)})
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}" if "Stopped." not in str(exc) else "Stopped.")
        finally:
            placer = None
            from .voice_match_worker import _free
            _free()
