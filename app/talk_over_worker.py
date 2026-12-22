"""v2.83: the second voice where people talk at once, on a thread of its own: who speaks when (once per recording, kept),
then DiCoW on the pieces with much talk-over. It only offers lines; nothing is written to a transcript."""
import logging
import os
import threading
import time
import warnings
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from . import crosstalk as ct
from . import dicow
from .voice_match_worker import VoiceMatchWorker, _free
from .local_model import goes_first


class TalkOverWorker(QObject):
    progress = Signal(str)
    finished = Signal(object)   # {"heard": [...], "turns": [...] or None when they were known, "pieces", "seconds"}
    failed = Signal(str)

    def __init__(self, recordings_dir, recording_id, audio_path, segments, turns=None, token="", device="cuda", download=False, writer=None, listener=None):
        """turns: [(start, end, voice group)] with the overlaps, None = not known; download: the user said yes to fetching the
        model; writer / listener: stand-ins for DiCoW and speaker identification (tests)."""
        super().__init__()
        self.sound = VoiceMatchWorker(recordings_dir, recording_id, audio_path, {}, [], [], {}, token, device)
        self.recording_id, self.segments, self.turns, self.token, self.device = recording_id, segments, turns, token, device
        self.download, self.writer, self.listener = download, writer, listener
        self._stop = threading.Event()

    def stop(self):
        self._stop.set()

    cancel = stop

    def _check(self, *_a, **_k):
        if self._stop.is_set():
            raise RuntimeError("Stopped.")

    def _who_speaks(self, samples):
        from .runtime import register_nvidia_dll_dirs
        register_nvidia_dll_dirs()
        os.environ["PYANNOTE_METRICS_ENABLED"] = "0"
        warnings.filterwarnings("ignore", message=r"[\s\S]*torchcodec is not installed correctly.*")
        import torch
        from pyannote.audio import Pipeline
        pipeline = Pipeline.from_pretrained("pyannote/speaker-diarization-community-1", token=self.token or None)
        pipeline.to(torch.device("cuda" if self.device == "cuda" and torch.cuda.is_available() else "cpu"))
        out = pipeline({"waveform": torch.from_numpy(samples.copy()).unsqueeze(0), "sample_rate": dicow.RATE}, hook=self._check)
        return [(round(t.start, 3), round(t.end, 3), str(g)) for t, _n, g in out.speaker_diarization.itertracks(yield_label=True)]

    def _model(self):
        where = dicow.folder()
        if where is None:
            if not self.download:
                raise RuntimeError("The DiCoW model is not on this PC.")
            self.progress.emit(f"Downloading DiCoW ({dicow.SIZE}) from Hugging Face… Stop works when it is done.")
            from huggingface_hub import snapshot_download
            snapshot_download(dicow.MODEL, revision=dicow.REVISION, allow_patterns=dicow.FILES)
            where = dicow.folder()
            self._check()
        from .runtime import register_nvidia_dll_dirs
        register_nvidia_dll_dirs()
        self.progress.emit("Loading DiCoW…")
        return dicow.Dicow(where, self.device).write

    @goes_first   # v2.86: a recap being written gives up the graphics card
    def run(self):
        started, writer, new = time.monotonic(), None, None
        try:
            self.progress.emit("Loading the sound…")
            samples = self.sound._samples(self.recording_id)
            if samples is None or not len(samples):
                raise RuntimeError("The recording could not be read.")
            turns = self.turns
            if turns is None:
                self.progress.emit("Listening to who speaks when (once per recording, a few minutes)…")
                turns = new = (self.listener or self._who_speaks)(samples)
                _free()
            self._check()
            spans, rate = ct.both_at_once(turns), dicow.RATE
            todo, heard = ct.pieces(spans, len(samples) / rate), []
            if todo:
                writer = self.writer or self._model()
            for n, a in enumerate(todo):
                self._check()
                if n % 5 == 0:
                    self.progress.emit(f"Hearing the second voice: piece {n + 1} of {len(todo)}…")
                here = [t for t in turns if t[0] < a + ct.PIECE and t[1] > a]
                talk = {}
                for x, y, g in here:
                    talk[g] = talk.get(g, 0) + min(y, a + ct.PIECE) - max(x, a)
                who = sorted(g for g, s in talk.items() if s >= 0.3)
                piece = samples[int(a * rate):int((a + ct.PIECE) * rate)]
                for k in range(0, len(who), 8):   # never more than eight at a time on the card
                    for g, lines in zip(who[k:k + 8], writer([(piece, dicow.who_speaks(here, g, a, ct.PIECE)) for g in who[k:k + 8]])):
                        heard += [(a + s, a + min(e, ct.PIECE), text, g, p) for s, e, text, p in lines]
            self.finished.emit({"heard": ct.second_voice(heard, self.segments, ct.people(turns, self.segments)), "turns": new, "pieces": len(todo),
                                "seconds": round(time.monotonic() - started)})
        except Exception as exc:
            if not self._stop.is_set():
                logging.getLogger("localsessionkeeper").warning("Second voices failed", exc_info=True)
            self.failed.emit("Stopped." if self._stop.is_set() else f"{type(exc).__name__}: {exc}")
        finally:
            writer = None
            _free()
