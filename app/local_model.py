"""v2.86: starts the small language model that lies on this PC, for one question, and closes it again (Qt-free).

The files are looked for in `local_model_folder` of config.json (default `overnight-models`): llama-server.exe (llama.cpp) and
a model file (*.gguf). It listens only on this PC, on a free port, and only answers who has the key made for that run. It is
closed after the answer, and Windows closes it when the app ends in any other way: it holds about 6 GB of the graphics card."""
import functools
import os
import secrets
import socket
import subprocess
import threading
import time
from pathlib import Path

CONTEXT = 16384    # tokens for the list and the answer together
START_SECONDS = 180


class Stopped(Exception):
    """You pressed Stop, or a transcription needed the graphics card."""


_UP = []     # the model programs this app has running now (one at most)
_JOBS = []   # transcriptions and speaker runs going on now


def running():
    """Whether a recap is being written (the reader of Other readings is in _UP too, so runs stop it; it does not count here)."""
    return any(not getattr(m, "reads_lines", False) for m in _UP)


_TURN = threading.RLock()   # v2.149: held by the run that has the graphics card (a 10 GB card holds one large model)


def card_in_use():
    """Whether a transcription, speaker or voice run is going on, in the main window or in any editor: everything else waits for it."""
    return bool(_JOBS)


def _told_to_stop(worker):
    return any(e is not None and hasattr(e, "is_set") and e.is_set() for e in (getattr(worker, n, None) for n in ("_stop", "_stop_event", "_cancel")))


def _never_began(worker):
    """Stopped while it waited for its turn: said in the worker's own way."""
    if hasattr(worker, "cancelled"):
        worker.cancelled.emit(worker.run_id)
    elif hasattr(worker, "recording_id") and hasattr(worker, "checkpoint_path"):   # a transcription
        worker.failed.emit(worker.recording_id, "Stopped before it began.")
    else:
        worker.failed.emit("Stopped.")


def goes_first(run):
    """For the run() of a transcription, speaker or voice worker. One at a time (v2.149): a second one waits here until the first is done, whichever
    window started it. And a recap being written is stopped, so its 6 GB of the graphics card are free."""
    @functools.wraps(run)
    def first(self, *a, **k):
        said = False
        while not _TURN.acquire(timeout=0.2):   # a run inside a run has it already
            if _told_to_stop(self):
                _never_began(self); return None
            if not said and hasattr(self, "progress"):
                said = True; self.progress.emit("Waiting for the graphics card: another run is using it…")
        _JOBS.append(self)
        try:
            for model in list(_UP):
                model.gave_way = True; model.stop(wait=10)
            return run(self, *a, **k)
        finally:
            _JOBS.remove(self); _TURN.release()
    return first


def unless(stop, question):
    """question() on a thread of its own; Stopped as soon as `stop` (an event) is set. For a program that cannot be told to stop (LM Studio,
    Ollama): its answer is not waited for, so the app can close."""
    out = []

    def work():
        try:
            out.append((question(), None))
        except Exception as e:
            out.append((None, e))
    thread = threading.Thread(target=work, daemon=True); thread.start()
    while thread.is_alive():
        if stop.is_set():
            raise Stopped()
        thread.join(0.1)
    answer, error = out[0]
    if error is not None:
        raise error
    return answer


def find(root):
    """(llama-server, model file) under `root`, or None. The newest model wins when there are more."""
    root = Path(root)
    if not root.is_dir():
        return None
    server = next(iter(sorted(root.rglob("llama-server.exe" if os.name == "nt" else "llama-server"))), None)
    models = [p for p in root.rglob("*.gguf") if "mmproj" not in p.name.casefold()]
    return (server, max(models, key=lambda p: p.stat().st_mtime)) if server and models else None


def folder(config=None):
    """Where the model files are: `local_model_folder` in config.json, beside the program unless it is a full path."""
    from .config import app_root
    return app_root() / str((config or {}).get("local_model_folder") or "overnight-models")


def model_name(path):
    """Qwen3.5-9B-Q4_K_M.gguf -> Qwen3.5-9B."""
    import re
    return re.sub(r"[-_.](?:UD-)?(?:I?Q\d\w*|BF16|F16)$", "", Path(path).stem, flags=re.I)


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _tie_to_this_program(proc):
    """Windows ends the model program when this one ends, also after a crash. Returns the handle to keep, or None."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes as w

    class Basic(ctypes.Structure):
        _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("LimitFlags", w.DWORD), ("c", ctypes.c_size_t), ("d", ctypes.c_size_t),
                    ("e", w.DWORD), ("f", ctypes.c_size_t), ("g", w.DWORD), ("h", w.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("Basic", Basic), ("io", ctypes.c_uint64 * 6), ("p", ctypes.c_size_t * 4)]
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = w.HANDLE
    k.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
    k.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
    k.CloseHandle.argtypes = [w.HANDLE]
    job = k.CreateJobObjectW(None, None)
    if not job:
        return None
    info = Extended(); info.Basic.LimitFlags = 0x2000   # KILL_ON_JOB_CLOSE
    if k.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)) and k.AssignProcessToJobObject(job, int(proc._handle)):
        return lambda: k.CloseHandle(job)
    k.CloseHandle(job)
    return None


class LocalModel:
    """with LocalModel(server, model) as m: answer = m.ask(text). stop() from another thread ends it at once."""

    def __init__(self, server, model, log=None, command=None):
        self.server, self.model, self.log, self.command = server, model, log, command
        self.proc, self._job, self._out, self._stop = None, None, None, threading.Event()
        self.key, self.url, self.gave_way = secrets.token_hex(16), "", False

    def __enter__(self):
        try:
            for reader in [m for m in _UP if getattr(m, "reads_lines", False)]:   # v2.90: Other readings gives way to a recap too
                reader.gave_way = True; reader.stop(wait=10)
            _UP.append(self)
            if card_in_use():
                self.gave_way = True; raise Stopped()
            self._start()
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(self, *_):
        self.close()

    def _start(self):
        port = _free_port()
        self.url = f"http://127.0.0.1:{port}/v1"
        # no number of layers given: what does not fit on the graphics card at that moment runs on the processor (slower)
        command = self.command or [str(self.server), "-m", str(self.model), "-c", str(CONTEXT), "-np", "1", "--jinja", "--reasoning-budget", "0",
                                   "--no-ui", "--no-slots", "--offline"]
        if self.log:
            Path(self.log).parent.mkdir(parents=True, exist_ok=True)
            self._out = open(self.log, "wb")
        if self._stop.is_set():
            raise Stopped()
        self.proc = subprocess.Popen([*command, "--host", "127.0.0.1", "--port", str(port)], stdin=subprocess.DEVNULL, stdout=self._out or subprocess.DEVNULL,
                                     stderr=subprocess.STDOUT, env={**os.environ, "LLAMA_API_KEY": self.key},
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self._job = _tie_to_this_program(self.proc)
        from .points_ai import _call
        until = time.monotonic() + START_SECONDS
        while True:
            if self._stop.is_set():
                raise Stopped()
            if self.proc.poll() is not None:
                raise RuntimeError(f"The model program stopped while starting (code {self.proc.returncode}).{self._last_words()}")
            try:
                _call(f"http://127.0.0.1:{port}/health", timeout=2.0, key=self.key)
                return
            except Exception:   # still loading the file
                pass
            if time.monotonic() > until:
                raise RuntimeError(f"The model was not ready after {START_SECONDS} seconds.{self._last_words()}")
            self._stop.wait(0.3)

    def _last_words(self):
        try:
            self._out.flush()
            lines = [l.strip() for l in Path(self.log).read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()]
            return " It said: " + lines[-1][:200] if lines else ""
        except Exception:
            return ""

    def ask(self, text, most=900, timeout=300.0):
        from .points_ai import ask
        try:
            return ask(self.url, "local", text, timeout=timeout, most=most, key=self.key)
        except Exception:
            if self._stop.is_set():
                raise Stopped() from None
            raise

    def stop(self, wait=0):
        self._stop.set()
        proc = self.proc
        if proc is not None and proc.poll() is None:
            proc.kill()
            if wait:
                try:
                    proc.wait(wait)
                except subprocess.TimeoutExpired:
                    pass

    def close(self):
        if self in _UP:
            _UP.remove(self)
        proc, self.proc = self.proc, None
        if proc is not None and proc.poll() is None:
            proc.kill()   # it keeps nothing: there is nothing to save
        if proc is not None:
            try:
                proc.wait(15)
            except subprocess.TimeoutExpired:
                pass
        if self._job is not None:
            self._job(); self._job = None
        if self._out is not None:
            self._out.close(); self._out = None


class RunningModel:
    """The same for a model program you started yourself (LM Studio, Ollama): asked, never started or closed."""

    def __init__(self, url, model):
        self.url, self.model, self.gave_way, self._stop = url, model, False, threading.Event()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def ask(self, text, most=900, timeout=300.0):
        from .points_ai import ask
        return unless(self._stop, lambda: ask(self.url, self.model, text, timeout=timeout, most=most))

    def stop(self, wait=0):
        self._stop.set()
