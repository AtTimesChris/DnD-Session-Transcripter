# Local SessionKeeper — v2.152

Local-first Windows desktop application for D&D recording management, transcription, speaker diarization, transcript correction and campaign terminology. Transcription and diarization run locally. No paid API or subscription is required.

## Install
Windows only.

1. Install [Python 3.11 (64-bit)](https://www.python.org/downloads/windows/), keeping the `py` launcher option ticked.
2. On this GitHub page choose **Code → Download ZIP**, then unzip it to a folder you can write to.
3. Double-click `INSTALL.bat`. It needs an internet connection and downloads several GB; with an NVIDIA GPU it also downloads the CUDA runtime (about 850 MB).
4. Double-click `RUN.bat`.

Your settings, database and recordings are created inside that folder on your own PC.

Speaker identification also needs a free Hugging Face account: accept the terms for [pyannote Community-1](https://huggingface.co/pyannote/speaker-diarization-community-1) and create a read token. The app asks for the token the first time.

## v2.152 (current)

- An autosave that cannot read the lines says so in the yellow bar. It was only in the log.
- A damaged autosaved draft is kept under another name and you are told. Before, nothing was said and your next change wrote over it.
- After Identify speakers one note names the steps that were not done (Match voices, Missed speech, Second voices, Other readings). When no safety copy of the database could be made before a run, such as on a full disk, you are told why.
- Load AI points (a folder) measures each session by its most Reviewed version and names the points it leaves out.
- Export to Obsidian names a session it could not export because its lines cannot be read.
- A line you removed as a duplicate stays away when its apostrophe is written the other way (don’t / don't).
- Taken out: the old book lookups at Google Books and Open Library, which nothing used any more. Books are looked up in D&D Beyond's own list, as before.
- Inside: which version stands for a session, who the DM is, cutting a text into words and cleaning a file name are each written once.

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

## Your data
`config.json`, `data/`, `recordings/`, `logs/`, `backups/`, `runtime/` and `.venv/` hold your own data and are never uploaded (see `.gitignore`). `config.example.json` shows the settings.
