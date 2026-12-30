"""The speaker model (pyannote Community-1): the one place that loads it, for Identify speakers, Match voices and Second voices."""
import os
import warnings

from .runtime import register_nvidia_dll_dirs

MODEL = "pyannote/speaker-diarization-community-1"


def ready():
    """What pyannote needs before it is imported: the graphics card's files, and no usage telemetry (this program is offline). -> its Pipeline"""
    register_nvidia_dll_dirs()
    os.environ["PYANNOTE_METRICS_ENABLED"] = "0"
    # TorchCodec is absent on purpose: the sound is handed over in memory. Only its expected warning is left out.
    warnings.filterwarnings("ignore", message=r"[\s\S]*torchcodec is not installed correctly.*")
    from pyannote.audio import Pipeline
    return Pipeline


def load(token, device, say=lambda text: None):
    """-> (the pipeline on the graphics card or the processor, whether it is on the card)"""
    pipeline = ready().from_pretrained(MODEL, token=token or None)
    import torch
    cuda = device == "cuda" and torch.cuda.is_available()
    say("Moving speaker model to GPU…" if cuda else "Preparing speaker model on CPU…")
    pipeline.to(torch.device("cuda" if cuda else "cpu"))
    return pipeline, cuda
