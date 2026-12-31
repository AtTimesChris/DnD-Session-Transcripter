# Local SessionKeeper — v2.154

Local-first Windows desktop application for D&D recording management, transcription, speaker diarization, transcript correction and campaign terminology. Transcription and diarization run locally. No paid API or subscription is required.

## Install
Windows only.

1. Install [Python 3.11 (64-bit)](https://www.python.org/downloads/windows/), keeping the `py` launcher option ticked.
2. On this GitHub page choose **Code → Download ZIP**, then unzip it to a folder you can write to.
3. Double-click `INSTALL.bat`. It needs an internet connection and downloads several GB; with an NVIDIA GPU it also downloads the CUDA runtime (about 850 MB).
4. Double-click `RUN.bat`.

Your settings, database and recordings are created inside that folder on your own PC.

Speaker identification also needs a free Hugging Face account: accept the terms for [pyannote Community-1](https://huggingface.co/pyannote/speaker-diarization-community-1) and create a read token. The app asks for the token the first time.

## v2.154 (current)

- A new character "from session N on" now counts in session N and after, also where the transcript still names the old one. Opening Who was in which session and pressing Save put the old one back.
- Keep as a quote on a line that is a quote already shows its note and keeps the lines you added. It used to cut the quote back to one line and lose the note you typed.
- Import reviewed work: when one new line holds the words of a line you chose and of the Reviewed line beside it, both come over. The second one's words were lost.
- Missed speech: a line you have not judged stays on the list when the stretch just beside it gets a line. It used to vanish for good.
- The kinds of names are one list everywhere. A Place, Creature, Faction or Character added from Correct names now counts in People and places, What happened and Player Assignment, also the ones you added before. Factions count there too.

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
