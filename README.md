# Local SessionKeeper — v2.155

Local-first Windows desktop application for D&D recording management, transcription, speaker diarization, transcript correction and campaign terminology. Transcription and diarization run locally. No paid API or subscription is required.

## Install
Windows only.

1. Install [Python 3.11 (64-bit)](https://www.python.org/downloads/windows/), keeping the `py` launcher option ticked.
2. On this GitHub page choose **Code → Download ZIP**, then unzip it to a folder you can write to.
3. Double-click `INSTALL.bat`. It needs an internet connection and downloads several GB; with an NVIDIA GPU it also downloads the CUDA runtime (about 850 MB).
4. Double-click `RUN.bat`.

Your settings, database and recordings are created inside that folder on your own PC.

Speaker identification also needs a free Hugging Face account: accept the terms for [pyannote Community-1](https://huggingface.co/pyannote/speaker-diarization-community-1) and create a read token. The app asks for the token the first time.

## v2.155 (current)

- Phone: a note typed there was cut at 300 letters without a word. It stays whole now. A change that could not be carried out is named in the log, so the reason can be found.
- Roll finder: a number of the DM's followed by “he doesn't hit you” is found as an attack that missed; its target is the one the DM said it goes for; damage corrected in the next breath (“sorry, it's four”) counts once.
- Roll finder: half or three-quarters cover counts in the AC only when it was said, by the one attacked or by the DM to them. What the DM says about advantage (pack tactics) is shown in the roll's note.
- “What came of it” has Damaged, on the PC and on the phone.
- Adding or editing a roll: loot keeps the die you gave it (any die); Died or Stable on a death save ends the fall in the figures; a concentration DC follows the damage when you correct it; cover counts when the AC comes from the character sheet.
- Merge previous takes your roll finder choices of the second line along, and Ctrl+Z takes them back. When it cannot tell which roll is which it says so.
- Quotes: when you gave the line another speaker after keeping it, the list says so (“now …”) and “Take over the speaker” changes it. The export names such quotes.
- Obsidian: a session with a new title no longer gets a second note without asking: rename the old one, or merge your own words into the new one. No is the default, and nothing is deleted.
- Compare and merge: Split new line keeps “Use new, replace Reviewed lines too”, and closing asks first. The edit report no longer counts a neighbour's words as removed, and “Speaker changed” is counted.
- Initiative window: pressing “+ Creature or guest” several times quickly keeps the newest row in view.
- Deleting a session or a campaign takes everything of it along (quotes, events and more stayed behind); all of it is in the copy made first.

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
