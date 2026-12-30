"""Run a child command and mirror its merged output to console and UTF-8 log."""
import argparse, os, subprocess, sys, time
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument("--log", required=True)
p.add_argument("command", nargs=argparse.REMAINDER)
a = p.parse_args()
cmd = a.command
if cmd and cmd[0] == "--": cmd = cmd[1:]
if not cmd: raise SystemExit("No command supplied")
log = Path(a.log); log.parent.mkdir(parents=True, exist_ok=True)
# v2.74: a log over 5 MB is put aside under a dated name and a new one started (nothing is deleted; Queue → Free disk
# space… lists the old ones). Kept in this file as well as app/cleanup.py because this script runs on its own.
try:
    if log.exists() and log.stat().st_size > 5 * 1024 * 1024:
        import time as _time
        log.rename(log.with_name(f"{log.stem}_{_time.strftime('%Y%m%d_%H%M%S')}{log.suffix}"))
except OSError:
    pass
with log.open("a", encoding="utf-8", errors="replace", newline="") as out:
    out.write("\n--- COMMAND: " + subprocess.list2cmdline(cmd) + " ---\n"); out.flush()
    # Tell the app this file already receives its console output, so it does not also write
    # every line itself (each log line appeared twice before v2.31).
    env = dict(os.environ, LSK_MIRRORED_LOG=str(log.resolve()), PYTHONUNBUFFERED="1")
    # v2.77: started without a console (pythonw, RUN_HIDDEN.bat or the desktop shortcut): no console window for the
    # app either, and its output goes only to the log
    # v2.145.1: pythonw started by the watcher (phone_door) does have a stdout, one that leads nowhere: Windows then opened a
    # black window for the app, and closing it ended the app
    hidden = sys.stdout is None or Path(sys.executable).stem.lower() == "pythonw"
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if hidden else 0
    proc = subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL if hidden else None,
                            text=True, encoding="utf-8", errors="replace", bufsize=1, universal_newlines=True, creationflags=flags)
    if not hidden and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")   # v2.83: a sign the console cannot show ended this script, and the log with it
    for line in proc.stdout:
        if not hidden:
            sys.stdout.write(line); sys.stdout.flush()
        out.write(line); out.flush()
    code = proc.wait()
    out.write(f"--- ENDED {time.strftime('%Y-%m-%d %H:%M:%S')}: exit code {code} ---\n"); out.flush()   # v2.83: also when it was ended from outside
    raise SystemExit(code)
