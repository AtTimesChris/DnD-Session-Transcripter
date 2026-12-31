# Local SessionKeeper — v2.159

Local-first Windows desktop application for D&D recording management, transcription, speaker diarization, transcript correction and campaign terminology. Transcription and diarization run locally. No paid API or subscription is required.

## Install
Windows only.

1. Install [Python 3.11 (64-bit)](https://www.python.org/downloads/windows/), keeping the `py` launcher option ticked.
2. On this GitHub page choose **Code → Download ZIP**, then unzip it to a folder you can write to.
3. Double-click `INSTALL.bat`. It needs an internet connection and downloads several GB; with an NVIDIA GPU it also downloads the CUDA runtime (about 850 MB).
4. Double-click `RUN.bat`.

Your settings, database and recordings are created inside that folder on your own PC.

Speaker identification also needs a free Hugging Face account: accept the terms for [pyannote Community-1](https://huggingface.co/pyannote/speaker-diarization-community-1) and create a read token. The app asks for the token the first time.

## v2.159 (current)

- Roll finder: damage taken back (“sorry, it's four”) takes back only the last number, and never that of somebody else. “He takes four as well” is one more hit, not a correction.
- Roll finder: cover the DM gives to one player no longer counts for another who is attacked after it, and “no cover any more” ends it.
- Merge previous: when both lines ask for a roll, your choice stays where it was and the program says so (it could end up on the wrong roll). A Result line, Target line or What for that points to the line that goes now comes along, and Ctrl+Z takes it back.
- Quotes: a quote with the line before added, kept again together with the line after, keeps all three lines. The question shows the quote as it will be.
- Obsidian: when two session notes are merged, your words from the old one stand under My notes, before any heading of yours after it, and no heading is there twice.
- Phone: sound that came in only partly stays when the PC no longer has that session's sound, and the page says that the rest is gone.
- Split at cursor is compared in the log too, as Split at | was.

## Optional: a small language model on your own PC
What happened → Recap from kept points… can write a short recap. It needs `llama-server.exe` (llama.cpp) and a model file (`*.gguf`) in the folder `overnight-models` beside the program (`local_model_folder` in config.json), or LM Studio / Ollama with its server on. The program starts the model itself and closes it afterwards; nothing leaves the PC.

Second voices (what someone said while another person was talking) uses [DiCoW](https://huggingface.co/BUT-FIT/DiCoW_v3_2) by BUT Speech@FIT (CC BY 4.0), a 3.8 GB model that is downloaded only after you say yes.

## Earlier versions
This page describes the newest version only. What changed in each version is kept in CHANGELOG.md in the program's own folder (it is not uploaded).

## Known limitations
- Voice-similarity matching needs pyannote to return speaker embeddings (`speaker_embeddings` on the pipeline output, pyannote.audio 4.x). If your version does not, re-check still works from reviewed segments alone; the result dialog says so. Similarity thresholds (`diarization_match_threshold`, default 0.60) have not been tuned on your recordings.
- A cluster that pyannote built from two different people cannot be split by relabelling; it is reported as "contains two people". Review the clips in it manually.
- Close the transcript editor before running Identify / re-check speakers (both write to the same transcript).
- Splitting one speaker into a new physical speaker ID is not included.

## Upgrade
1. Close SessionKeeper and back up `data`, `recordings`, `config.json`, `backups` and `runtime`.
2. Unzip the release overlay over your existing folder (it never contains `config.json`, `.venv`, `data` or `recordings`).
3. Run `RUN.bat`. Run `INSTALL.bat` again if the `requirements` files changed. The database upgrades itself on first start.

## Put a backup back
**One deleted recording or version:** Recording → Put back a deleted recording or version…, and choose its copy.

**Everything, from the backup folder:**
1. Close SessionKeeper, and the watcher if it is on.
2. In the program's `data` folder, move `localsessionkeeper.sqlite3` and any `localsessionkeeper.sqlite3-wal` and `-shm` to another folder. Do not delete them: they are the way back.
3. Open the newest `localsessionkeeper_<date>.zip` in the backup folder and copy the `.sqlite3` file in it to `data`, under the name `localsessionkeeper.sqlite3`.
4. Start the program and look at a session you know. What you did after the date of that backup is not in it.

Copies on this PC (`backups` folder, `.sqlite3`) go back the same way. If the settings are damaged, the backup folder holds copies of `config.json` too.

## Your data
`config.json`, `data/`, `recordings/`, `logs/`, `backups/`, `runtime/` and `.venv/` hold your own data and are never uploaded (see `.gitignore`). `config.example.json` shows the settings.
