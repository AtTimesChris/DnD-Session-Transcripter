"""v2.82 (B1): makes the voice fingerprint of each line and compares them (line_voice), on a thread of its own."""
import logging
import os
import threading
import time
import warnings
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from . import line_voice as lv
from .range_transcribe import SAMPLE_RATE
from .runtime import register_nvidia_dll_dirs
from .local_model import goes_first

EDGE = 0.25          # the second fingerprint hears this much more on each side
LEAST_SAMPLES = 8000   # shorter sound is repeated up to half a second


def sound(samples, start, end):
    import numpy as np
    x = samples[max(0, int(start * SAMPLE_RATE)):max(0, int(end * SAMPLE_RATE))]
    if 0 < len(x) < LEAST_SAMPLES:
        x = np.tile(x, int(np.ceil(LEAST_SAMPLES / len(x))))[:LEAST_SAMPLES]
    return x


def _free():
    """Give the graphics card's memory back."""
    try:
        import gc
        import sys
        gc.collect()
        if "torch" in sys.modules and sys.modules["torch"].cuda.is_available():
            sys.modules["torch"].cuda.empty_cache()
    except Exception:
        pass


class VoiceMatchWorker(QObject):
    progress = Signal(str)
    finished = Signal(object)   # {"found": {edit_id: (person, score)}, "new": {(recording, key): bytes}, "seconds", ...}
    failed = Signal(str)

    def __init__(self, recordings_dir, recording_id, audio_path, lines, own, others, known, token="", device="cuda", embedder=None, overlaps=None, find_overlaps=None):
        """lines: {edit_id: (recording, key)} to name; own / others: [((recording, key), person)] (see line_voice.recognise);
        known: {(recording, key): vector} kept from earlier runs; embedder: function samples -> vector (tests);
        overlaps: where people talk over each other in this recording, None = not known yet: it is listened for (about 7 s for
        two hours); find_overlaps: samples -> spans (tests)."""
        super().__init__()
        self.recordings_dir, self.recording_id, self.audio_path = recordings_dir, recording_id, audio_path
        self.lines, self.own, self.others, self.known = dict(lines), list(own), list(others), dict(known)
        self.token, self.device, self.embedder = token, device, embedder
        self.overlaps, self.find_overlaps = overlaps, find_overlaps
        self._stop = threading.Event()

    def stop(self):
        self._stop.set()

    cancel = stop   # v2.83: the main window's Stop and closing call it like the speaker identification worker's

    def _load(self):
        register_nvidia_dll_dirs()
        os.environ["PYANNOTE_METRICS_ENABLED"] = "0"   # no telemetry, as in diarization.py
        warnings.filterwarnings("ignore", message=r"[\s\S]*torchcodec is not installed correctly.*")
        import numpy as np
        import torch
        from pyannote.audio import Pipeline
        pipeline = Pipeline.from_pretrained("pyannote/speaker-diarization-community-1", token=self.token or None)
        pipeline.to(torch.device("cuda" if self.device == "cuda" and torch.cuda.is_available() else "cpu"))
        if self.find_overlaps is None:
            self.find_overlaps = lambda samples: self._two_voices(pipeline, torch, samples)
        model = pipeline._embedding   # the voice model inside Community-1 (pyannote.audio is pinned at 4.0.7)
        return lambda x: np.asarray(model(torch.from_numpy(x.copy())[None, None]))[0]

    @staticmethod
    def _two_voices(pipeline, torch, samples):
        """Where two people talk at once, from the part of Community-1 that hears who speaks when (as in Identify speakers)."""
        from .crosstalk import from_frames
        heard = pipeline.get_segmentations({"waveform": torch.from_numpy(samples.copy()).unsqueeze(0), "sample_rate": SAMPLE_RATE})
        count = pipeline.speaker_count(heard, pipeline._segmentation.model.receptive_field, warm_up=(0.0, 0.0))
        return from_frames(count.data[:, 0] >= 2, count.sliding_window.step, count.sliding_window.start)

    def _samples(self, recording):
        """The prepared audio of a recording, or None for another session whose audio is not there any more."""
        import wave

        import numpy as np
        path = Path(self.recordings_dir) / "processed_audio" / f"{recording}.wav"
        if recording == self.recording_id:
            from .media import normalise_audio
            path = normalise_audio(self.audio_path, str(path), self.progress.emit)
        elif not path.is_file():
            return None
        with wave.open(str(path), "rb") as f:
            if (f.getsampwidth(), f.getframerate(), f.getnchannels()) != (2, SAMPLE_RATE, 1):
                return None
            return np.frombuffer(f.readframes(f.getnframes()), dtype="<i2").astype(np.float32) / 32768.0

    @goes_first   # v2.86: a recap being written gives up the graphics card
    def run(self):
        started, embed = time.monotonic(), None
        try:
            wanted = {}
            for rec, key in list(self.lines.values()) + [k for k, _who in self.own + self.others]:
                if (rec, key) not in self.known:
                    wanted.setdefault(rec, set()).add(key)
            total, done, new = sum(len(v) for v in wanted.values()), 0, {}
            unknown = self.overlaps is None and (self.embedder is None or self.find_overlaps is not None)
            if total or unknown:
                self.progress.emit("Loading the voice model…")
                embed = self.embedder or self._load()
            if unknown:
                self.progress.emit("Listening for people talking over each other…")
                try:
                    samples = self._samples(self.recording_id)
                    self.overlaps = self.find_overlaps(samples) if samples is not None and len(samples) else None
                except Exception:   # a help, not a must: the voices are compared without it
                    logging.getLogger("localsessionkeeper").warning("Could not listen for talk-over", exc_info=True)
            for rec in sorted(wanted, key=lambda r: r != self.recording_id):
                samples = self._samples(rec)
                for a, b in sorted(wanted[rec]):
                    if self._stop.is_set():
                        raise RuntimeError("Stopped.")
                    done += 1
                    if done % 25 == 1:
                        self.progress.emit(f"Listening to line {done} of {total}…")
                    if samples is None:
                        continue
                    exact, wide = sound(samples, a / 1000, b / 1000), sound(samples, a / 1000 - EDGE, b / 1000 + EDGE)
                    vector = lv.fingerprint(embed(exact), embed(wide)) if len(exact) and len(wide) else None
                    if vector is not None:
                        new[(rec, (a, b))] = vector
            self.progress.emit("Comparing the voices…")
            found = lv.recognise({**self.known, **new}, self.own, self.others, self.lines, self.overlaps)
            self.finished.emit({"found": found, "new": {k: lv.pack(v) for k, v in new.items()}, "overlaps": self.overlaps,
                                "seconds": round(time.monotonic() - started, 1)})
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")
        finally:
            embed = self.find_overlaps = None   # both hold the model
            _free()


def talk_over_in(recordings_dir, recordings, token="", device="cuda", load=None):
    """{recording: spans} of where people talk at once, for recordings whose prepared audio is on this PC (about 7 s each).
    Whatever goes wrong leaves a recording out: Match voices then works without it. load: gives samples -> spans (tests)."""
    recordings = [r for r in recordings if (Path(recordings_dir) / "processed_audio" / f"{r}.wav").is_file()]
    if not recordings:
        return {}
    out, w = {}, VoiceMatchWorker(recordings_dir, "", "", {}, [], [], {}, token, device)
    try:
        if load:
            w.find_overlaps = load()
        else:
            w._load()
        for rec in recordings:
            samples = w._samples(rec)
            if samples is not None and len(samples):
                out[rec] = w.find_overlaps(samples)
    except Exception:
        logging.getLogger("localsessionkeeper").warning("Could not listen for talk-over", exc_info=True)
    finally:
        w.find_overlaps = None
        _free()
    return out
