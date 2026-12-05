# Local SessionKeeper — v2.64.1

Local-first Windows desktop application for D&D recording management, transcription, speaker diarization, transcript correction and campaign terminology. Transcription and diarization run locally. No paid API or subscription is required.

## Install
Windows only.

1. Install [Python 3.11 (64-bit)](https://www.python.org/downloads/windows/), keeping the `py` launcher option ticked.
2. On this GitHub page choose **Code → Download ZIP**, then unzip it to a folder you can write to.
3. Double-click `INSTALL.bat`. It needs an internet connection and downloads several GB; with an NVIDIA GPU it also downloads the CUDA runtime (about 850 MB).
4. Double-click `RUN.bat`.

Your settings, database and recordings are created inside that folder on your own PC.

Speaker identification also needs a free Hugging Face account: accept the terms for [pyannote Community-1](https://huggingface.co/pyannote/speaker-diarization-community-1) and create a read token. The app asks for the token the first time.

## v2.64 (current)

Remove speaker…, Review duplicates… and Unknown speakers… in the editor; the listening choice remembered; Compare and merge rows sized right; "No rolls up to here" and a session timeline in the roll finder; Ctrl+Shift keys put an editor line in the Add roll window. Before that, v2.63.1: the Add roll window shows only the chosen type's fields, takes typed numbers, re-rolls and passive scores, leaves the editor usable, and Edit roll… works on any folder. v2.63: the roll finder's Add roll window takes the whole roll: its lines (asked, roll, damage, result), what goes with the type (target, hit, damage and killed for an attack; a DC or the other side's rolls for a check; healing; Loot and types of your own), damage of an earlier attack, and a row already found on the line can be filled in instead. Re-transcribing a stretch handles an old repeated line and, if you choose, Reviewed lines in one row. In v2.62: helps for checking rolls: repeated overlapping lines are listed and counted once, whose turn it is and the bonus said check Who, setting Who offers the line's speaker, a Next unsure button, Mark roll at line… in the editor, and `python -m app.roll_eval` to score the roll finder. In v2.61.1: a tie in a roll finder contest goes to the roller ("if it meets it beats"). Before that, in v2.61: The roll finder shows every attack as a folder, like the checks: what it was for, the target, the roll, its damage, damage taken and what the DM said came of it, with the target guessed from what was said before and the damage explained from the character sheet. Several rows can be set at once, each of the DM's rolls in a contest has its own Adv / Dis, and fixes from testing. Details in CHANGELOG.md.

Earlier versions: the "Versions at a glance" list at the top of CHANGELOG.md.

## Known limitations
- Voice-similarity matching needs pyannote to return speaker embeddings (`speaker_embeddings` on the pipeline output, pyannote.audio 4.x). If your version does not, re-check still works from reviewed segments alone; the result dialog says so. Similarity thresholds (`diarization_match_threshold`, default 0.60) have not been tuned on your recordings.
- A cluster that pyannote built from two different people cannot be split by relabelling; it is reported as "contains two people". Review the clips in it manually.
- Close the transcript editor before running Identify / re-check speakers (both write to the same transcript).
- Splitting one speaker into a new physical speaker ID is not included.

## Upgrade
1. Close SessionKeeper and back up `data`, `recordings`, `config.json`, `backups` and `runtime`.
2. Unzip the release overlay over your existing folder (it never contains `config.json`, `.venv`, `data` or `recordings`).
3. Run `RUN.bat`. Run `INSTALL.bat` again if the `requirements` files changed. The database upgrades itself on first start.

## Your data
`config.json`, `data/`, `recordings/`, `logs/`, `backups/`, `runtime/` and `.venv/` hold your own data and are never uploaded (see `.gitignore`). `config.example.json` shows the settings.
