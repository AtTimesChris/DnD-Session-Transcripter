"""v2.57.1: time left for speaker identification (Qt-free, unit-tested).

pyannote's progress hook reports two long steps batch by batch: "segmentation" (when people speak) and "embeddings"
(a voice print for each stretch). Clustering and matching to the transcript come after, with no progress reported.

The step being run is estimated from its own speed, as transcription does: elapsed * (total - done) / done.
The steps not yet started are estimated from the last run on the same device (seconds of work per hour of audio,
saved in data\\diarization_timing.json). Without an earlier run, only the current step's time left is shown.
"""
import json
import time
from pathlib import Path

STEPS = ("segmentation", "embeddings", "rest")   # "rest": clustering and matching, no progress reported
LABELS = {"segmentation": "finding when people speak", "embeddings": "learning each voice"}
MIN_ELAPSED = 3.0   # seconds of a step before its speed is trusted


def clock(seconds):
    seconds = max(0, int(round(seconds)))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def load_rates(path, device):
    """{step: seconds per hour of audio} from the last run on this device, or {}."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        rates = data.get(device) or {}
        return {k: float(v) for k, v in rates.items() if k in STEPS and float(v) > 0}
    except Exception:
        return {}


def save_rates(path, device, rates):
    """Keep this run's rates for the device (other devices' entries stay). Never raises."""
    try:
        path = Path(path)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                data = {}
        except Exception:
            data = {}
        data[device] = {k: round(float(v), 2) for k, v in rates.items() if k in STEPS and v and v > 0}
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except Exception:
        pass


class DiarizationProgress:
    def __init__(self, audio_seconds, rates=None, now=time.monotonic):
        self.audio_hours = max(0.0, float(audio_seconds or 0)) / 3600.0
        self.rates = dict(rates or {})
        self.now = now
        self.started = {}
        self.ended = {}
        self.step = None

    def _later_estimate(self, step):
        """Seconds for the steps after `step` from the last run, or None when one of them is unknown."""
        later = STEPS[STEPS.index(step) + 1:]
        if not self.audio_hours or any(k not in self.rates for k in later):
            return None
        return sum(self.rates[k] * self.audio_hours for k in later)

    def update(self, step, completed, total):
        """(message, percent) for a hook call with progress, else None. percent is of the whole run when the later
        steps are known, else of this step."""
        if step not in LABELS or not total:
            return None
        t = self.now()
        if step not in self.started:
            self.started[step] = t
            if self.step and self.step != step and self.step not in self.ended:
                self.ended[self.step] = t
            self.step = step
        completed = max(0, min(int(completed or 0), int(total)))
        if completed >= total and step not in self.ended:
            self.ended[step] = t
        elapsed = t - self.started[step]
        number = STEPS.index(step) + 1
        head = f"Identifying speakers · step {number} of 2, {LABELS[step]}"
        step_pct = completed / total * 100.0
        later = self._later_estimate(step)
        if completed <= 0 or elapsed < MIN_ELAPSED:
            pct = step_pct if later is None else min(99.0, self._done_share(step, step_pct))
            return f"{head} · {step_pct:.0f}% · calculating estimate…", pct
        left_here = elapsed * (total - completed) / completed
        if later is None:
            return f"{head} · {step_pct:.0f}% · about {clock(left_here)} left in this step", step_pct
        left = left_here + later
        spent = t - min(self.started.values())
        pct = min(99.0, spent / (spent + left) * 100.0) if spent + left > 0 else 0.0
        return f"{head} · about {clock(left)} remaining", pct

    def _done_share(self, step, step_pct):
        """Before a step's speed is known: the share of the whole run done, from the last run's rates."""
        weights = [self.rates.get(k, 0.0) for k in STEPS]
        whole = sum(weights)
        if not whole:
            return step_pct
        i = STEPS.index(step)
        return (sum(weights[:i]) + weights[i] * step_pct / 100.0) / whole * 100.0

    def rest_message(self):
        """When the measured steps are over: the time left for clustering and matching, from the last run."""
        if "rest" in self.rates and self.audio_hours:
            return f"Identifying speakers · grouping voices · about {clock(self.rates['rest'] * self.audio_hours)} remaining"
        return "Identifying speakers · grouping voices (no estimate until one run has finished on this device)…"

    def rates_for(self, finished_at):
        """This run's {step: seconds per hour of audio}; `finished_at` is when matching to the transcript ended."""
        if not self.audio_hours:
            return {}
        out = {}
        for step in ("segmentation", "embeddings"):
            if step in self.started and step in self.ended:
                out[step] = (self.ended[step] - self.started[step]) / self.audio_hours
        if "embeddings" in self.ended:
            out["rest"] = max(0.0, finished_at - self.ended["embeddings"]) / self.audio_hours
        return out
