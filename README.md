# Local SessionKeeper — v2.153

Local-first Windows desktop application for D&D recording management, transcription, speaker diarization, transcript correction and campaign terminology. Transcription and diarization run locally. No paid API or subscription is required.

## Install
Windows only.

1. Install [Python 3.11 (64-bit)](https://www.python.org/downloads/windows/), keeping the `py` launcher option ticked.
2. On this GitHub page choose **Code → Download ZIP**, then unzip it to a folder you can write to.
3. Double-click `INSTALL.bat`. It needs an internet connection and downloads several GB; with an NVIDIA GPU it also downloads the CUDA runtime (about 850 MB).
4. Double-click `RUN.bat`.

Your settings, database and recordings are created inside that folder on your own PC.

Speaker identification also needs a free Hugging Face account: accept the terms for [pyannote Community-1](https://huggingface.co/pyannote/speaker-diarization-community-1) and create a read token. The app asks for the token the first time.

## v2.153 (current)

- Delete version names its Reviewed lines and roll choices, asks you to type DELETE and saves a copy first. New: Recording → Put back a deleted recording or version…. How to put a whole backup back is in the README.
- Keep your Reviewed lines also brings the roll choices, added rolls and Said as of those lines. It is asked when you add a session to the queue, so the queue no longer waits at night.
- The queue no longer changes the campaign or session you have chosen. Stop now also stops sessions that start by themselves, and No leaves the queue on. The program no longer closes by itself after a stop that was held back.
- The daily backup is looked at every hour, so a program left open for days is backed up too. A mistake in config.json is said at the start and not written over. A start that fails, and a button that fails, say so.
- An autosaved draft that is older than the saved version (after Identify speakers or an import) says so with both times, and No is the default. Identify speakers and Import reviewed work ask you to look at a draft first.
- Undo merge (speakers) takes back only the merge: it also undid everything you corrected since. Ctrl+Z after Merge speakers, Remove speaker and Reset brings back who the speakers are too, and Reset names the Reviewed ticks it takes off.
- Split at cursor keeps your roll choices with the first part of the line; Merge previous says when the second line had some.
- Unknown speakers and Review duplicates leave a line you changed in the editor meanwhile, and the last copy of a line is never removed. Replace changes the match you see selected. Re-transcribe no longer offers lines you removed.
- Ctrl+Z in the roll finder gives back the choice before, also for Who, Asked for, Used, Target, Result and AC.
- Who was in which session keeps an earlier character in its session, and the export to Obsidian uses it. A D&D Beyond link stays when you import a character that is in the list already or merge two names.
- Obsidian notes are written whole or not at all, so a full disk cannot empty one; quotes in a title no longer break a note's properties; two sessions with the same title get a note each. The backup folder shows the most Reviewed version of each session.
- A stretch marked Not a fight no longer wins Biggest hit or First Blood, and damage per hit counts only the hits whose damage was said. A learned voice under a wrong name goes when you correct it. Two sessions with the same file name are two in the Campaign summary.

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
