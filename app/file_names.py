"""A title as the name of a file or folder: the signs Windows does not allow are taken out. Qt-free."""
import hashlib
import os
import re
import time
from pathlib import Path

_NOT_ALLOWED = r'[<>:"/\\|?*\x00-\x1f]'


def clean(text, sign="_", empty="Untitled", together=False):
    """sign: what stands in the place of such a sign; together: one for several in a row; empty: the name when nothing is left."""
    return re.sub(_NOT_ALLOWED + ("+" if together else ""), sign, str(text or "")).strip(" .") or empty


def _made_when(path, like):
    """The date a file was made, taken over from another one (Obsidian sorts by it). Windows only; when it cannot be done nothing is said."""
    try:
        import ctypes
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True); k.CreateFileW.restype = wintypes.HANDLE
        k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        k.SetFileTime.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]; k.CloseHandle.argtypes = [wintypes.HANDLE]
        n = like.stat().st_ctime_ns // 100 + 116444736000000000
        when = wintypes.FILETIME(n & 0xFFFFFFFF, n >> 32); h = k.CreateFileW(str(path), 0x100, 7, None, 3, 0, None)
        if h not in (None, wintypes.HANDLE(-1).value):
            k.SetFileTime(h, ctypes.byref(when), None, None); k.CloseHandle(h)
    except (OSError, AttributeError, ImportError, ValueError):
        pass


def write_whole(path, text):
    """v2.153: write a text over a file that may hold the user's own words: first whole beside it, then put in its place. A full disk or a NAS that
    goes away leaves the old file as it was (opening it to write empties it first)."""
    path = Path(path); mark = "." + hashlib.md5(path.name.encode("utf-8", "replace")).hexdigest()[:10]
    beside, old = path.with_name(mark + ".sk-tmp"), path.with_name(mark + ".sk-old")
    str(text).encode("utf-8")   # what cannot be written fails here
    try:
        beside.write_text(text, encoding="utf-8")
        if path.exists():
            _made_when(beside, path)
        for wait in (0.1, 0.3, 0.6, None):   # a virus scanner or a sync program may hold it for a moment
            try:
                os.replace(beside, path); return
            except PermissionError:
                if wait is not None:
                    time.sleep(wait)
        was = path.read_bytes(); old.write_bytes(was)   # a program has it open and lets nobody replace it: written as it was before, with a copy beside it
        try:
            path.write_text(text, encoding="utf-8")
        except OSError:
            if path.read_bytes() == was:
                old.unlink(missing_ok=True)
            raise
        old.unlink(missing_ok=True)
    finally:
        beside.unlink(missing_ok=True)


def yaml_quote(value):
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ") + '"'


def apart(names, ending=False, same=lambda name: str(name).casefold()):
    """v2.153: the names, each one its own: the second "Game 1" becomes "Game 1 (2)" (ending: before its .m4a). same: what counts as the same name."""
    seen, out = set(), []
    for name in names:
        stem, dot, end = str(name).rpartition(".") if ending and "." in str(name) else (str(name), "", "")
        new, n = str(name), 1
        while same(new) in seen:
            n += 1; new = f"{stem} ({n}){dot}{end}"
        seen.add(same(new)); out.append(new)
    return out
