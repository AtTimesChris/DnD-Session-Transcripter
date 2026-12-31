# CLAUDE.md (current: v2.160)

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Local SessionKeeper: an offline Windows desktop app (Python 3.11, PySide6, SQLite) that turns D&D session recordings into
reviewed transcripts and campaign notes. Pipeline: FFmpeg (16 kHz mono WAV in `recordings/processed_audio/`) →
faster-whisper large-v3 (CUDA) → pyannote speaker identification → transcript editor (review, names, rolls) → Obsidian
Markdown export. Network use: D&D Beyond (characters, book list, the game log on a click), the Hugging Face model downloads (Whisper, pyannote, DiCoW) and GitHub (the CUDA runtime installer); the phone page (off until switched on) listens on 127.0.0.1 only and is passed on over https by `tailscale serve --tls-terminated-tcp --proxy-protocol=1` (its `--http` mode gave 404s), never Funnel; What happened may also ask a language model on this PC (only an address on this PC is accepted; for a recap `local_model` starts llama-server itself and closes it). Since 2026-12-10 the program lives in `D:\Program Files - Mine\SesshKeeper` itself; the old `v2.29` copy is gone. The version is `APP_VERSION` in `app/config.py` (also echoed in the three .bat files).

## Commands

The user runs `INSTALL.bat`, `RUN.bat` (log in `logs\LocalSessionKeeper.log`) and `RUN_TESTS.bat`. From the Bash tool:

```bash
QT_QPA_PLATFORM=offscreen .venv/Scripts/python.exe -m pytest -q tests                  # whole suite
QT_QPA_PLATFORM=offscreen .venv/Scripts/python.exe -m pytest -q tests -k book_levels   # one area
.venv/Scripts/python.exe -m py_compile app/*.py                                        # quick syntax check
.venv/Scripts/python.exe -m app.roll_eval [--items] [--save NAME] [--compare NAME] [--history]      # score the roll finder (copies the DB)
.venv/Scripts/python.exe -m app.transcript_eval [--people] [--common N] [--save NAME]   # word error rate against the Reviewed text (read only)
```

Whole suite in about 1.5 minutes, on a copy, also while you edit: `bash tools/fast_tests.sh` (`bash tools/fast_tests.sh -k word` for a part). Qt must be offscreen (GUI tests build real widgets). Two more testers, both outside git: `AutoTester\` (`OFFSCREEN_TEST.bat`, and `ONSCREEN_TEST.bat`, which takes over mouse and keyboard: ask first; it takes the display nobody watches something on, `--more` when another run follows, so its frame turns green only after the last; steps in `autotest_project.py`; never two at once; never edit it or `app/` during a run; a step presses what the user presses with `hands.py` (`ctx.press`, `menu`, `context`, `cell`, `line`, `choose`, `fill`; boxes are answered from `ctx.next`), names in `breaks=` what is broken to prove it can fail, else its pass is refused, and in `also=` other tests it answers; `--todo` lists the tests without a step) and `GUIDED_TEST.bat` (one open test at a time for the user). If pytest is missing from the venv, install it to a scratch folder
on `PYTHONPATH`; do not change the venv. No linter or build step. New tests go in `tests/test_vNNN_*.py`.
Patch scripts written through a Bash heredoc lose backslashes (`\\` becomes `\`, a backslash at a line end joins lines):
use the Edit tool for lines with backslashes, and re-check with grep. Score detection changes with `app.roll_eval`
(baselines in `data/roll_answers/scores`) before keeping them.

## Architecture

- `app/main.py` starts the QApplication, installs `wheel_guard` and opens `main_window.MainWindow`. `config.json` is written only by the running
  program: `config.save_config` does nothing until `main.py` calls `let_this_program_save` (never call that in a script or test).
- `app/database.py` is the only data layer: `CREATE TABLE IF NOT EXISTS` plus additive migrations in
  `Database.__init__` (`PRAGMA table_info`, then `ALTER TABLE ADD COLUMN`); no migration files. SQLite connections are
  thread-bound: read on the GUI thread before `background.run_blocking_in_thread`.
- Transcript versions are rows in `transcript_runs`. Segments carry `speaker_confirmed` ("Reviewed"): **reviewed
  segments are never changed by any automatic pass.**
- Who was in which session (v2.135): `people.attendance` works it out (players and DM everywhere, guests where named); `session_cast` holds only what the user set. The
  editor and roll finder read characters with `db.player_characters(campaign, recording)`, so an earlier character stays right in earlier sessions.
- Player Assignment is the one place for player, role, character and D&D Beyond link (v2.137; the link is stored in `campaign_dictionary.source_url`). `people.differences` finds
  transcripts that say otherwise, `db.bring_in_line` puts them right, only after asking.
- Line times (v2.137): `line_times` (logic) → `line_times_worker` (Whisper places the known words) → `line_times_window`. An edge the user set by hand is never listed; a Reviewed line changes only when the user takes it.
  v2.138: a line is never made shorter over speech no line has (`_unwritten`, from Identify speakers' turns); `line_times_desk` shows and adds what is said around it. A line that repeats another (`dedupe.doubled_ids`) gets no new times: Review duplicates first (Remove or Merge). Never Clear when the time gained lies on somebody else (`_into`, v2.140).
- Missed speech rows (v2.140): `who` (chosen by the user, never changed by voices), `voice` [speaker, score], `group`; read them with `missed_speech.speaker_of`. `|` and `{name}` there go through the editor's `_markup_plan`.
- The phone page (v2.122, docs/PHONE_PAGE_PLAN.md): `phone_server` (HTTP, checks who asks) → `phone_desk` (on the GUI thread, one request at a time) drives the real editor and a roll finder that is not shown (`for_phone`).
  No roll or line rules in `phone_*`; nothing a request reaches may open a question on the PC (pass the answer in: `_set_outcome(reason=)`, `_save_roll(how=)`, `apply_line_changes(ask=False)`). A roll is added or edited by filling in the real `AddRollDialog` (`app/roll_form.py`) (`_roll_form(fill=)`), never shown.
  The watcher (v2.145, `phone_door`, a process of its own, no Qt, no database): while it is on, Tailscale leads to it (8764) and it hands the connection through to the page (8765), or asks the open program for the page through
  `one_copy`'s pipe (`main_window.phone_called`). For the phone it reads only `data/phone_door.json`; whoever changes who may use the page must `_tell` it. Tests must set `data_dir` to a folder of their own.
  On the phone without the PC (v2.146): `WORKER` keeps the page, IndexedDB the sessions taken along (`do_pack`, `/small`); while `S.local` is set, `call()` is answered by `fromKept` and nothing reaches the PC. `_stamp` must give
  the same for the editor's lines and the saved ones. Test this part in headless Edge / Chrome: the app's built-in browser has no service workers.
  Work without the PC (v2.147): a change is an op in the store `work`, played over the copy (`applyWork`) and carried out by `phone_waiting.do_send` through the same `do_...` as a tap. A new `do_...` that
  changes something needs a case in `fromKept` and `applyWork`, its name in `LINE_WORK` / `ROLL_WORK`, and a place in `inWords`.
  v2.158: Take all / Update all go through `takeMany` (`isOld`, `isYours`: work that waits is never overwritten); `tests/test_v2158_phone_many.Browser` drives the real page in a headless Edge: use it for new page work.
  v2.148: `phone_same` holds the phone's copies of rules (note, guessed lines, `{name}`, table, stats): change one in the program and change it there (`test_v2148_same_rules` compares them). `phone_sound`: the editor's player worked from the phone.
  Try phone work on a copy of real sessions too (read-only backup into the scratchpad, deleted after): made-up ones missed an empty list. What is packed must not reuse a name the row has (`a` is its time).
- Long work runs on QThreads / workers (`transcription`, `diarization` + `speaker_recheck`, `range_transcribe`); the
  main window's `processing_tasks` queue starts them one at a time.
- `transcript_editor.TranscriptEditor` rows are lazy and recycled: always use `_row_text`, `_set_row_text`,
  `_row_segment`, `_row_speaker`, `_ensure_row`, never `cellWidget`. Edits go through `_schedule_draft_save`.
- The roll finder, What happened and Session summary open from the main window without the editor on screen (v2.141, v2.142, `main_window._open_beside`; the summary has a roll finder that is not shown, `in_finder`): the editor runs hidden (`keep_out_of_sight`), closes saved with its last window, and `come_up` shows it. Their playback bar is `play_bar`, on the editor's player.
- A delegate that opens a list in a cell passes it through `cell_list.solid` (the dark style is see-through); look at pictures of new lists in the dark windows11 style.
- Windows opened from the editor (roll finder, Correct names, Alternatives) are non-modal, read the editor through
  callbacks, and close with it.
- The editor's speakers under the lines fold with "Show / Hide speakers"; the vocabulary suggestions are one row above the
  buttons (beside the speakers when shown); rarer commands are in the Lines / Speakers / Transcript menus. What happened is
  `points_window` (its model on this PC: `points_ai`), and the voice workers are `voice_match_worker` and
  `talk_over_worker` (`dicow`).
- Qt-free logic lives in its own modules in `app/` (`ls app`; each starts with what it does) and is tested there: put new logic in one of these, not in a window. `one_copy` (used by `main.py` only) keeps the app to one
  copy per data folder. `icon` holds the d20 icon and the Windows AppUserModelID shared with `make_shortcut.ps1`. Review windows (duplicates, Unknown speakers) are in
  `review_windows` and return choices; the editor applies them by line id with `_undo_capture` before and after.
- Rolls added by hand are roll finder choices `added|n` → JSON (`manual_roll.event_from_manual` builds their event);
  their choices are set in memory with setdefault, so a choice made later in the roll finder wins. They are answers
  (ticked), never counted as found by `roll_eval`.
- Roll finder: rows are of three types (`roll`, `taken`, `line`); only `roll` / `taken` reach the roll log and stats.
  Choices live in `roll_overrides` by line key; detection changes are re-scored with `roll_eval.py` before keeping.
  Details: docs/DESIGN_NOTES "Roll finder: how it is built".
- The editor's table is `lines_table.LinesTable` (v2.160): a box in a cell that gets the focus never changes which lines are chosen while Ctrl is held; the program moving to a line (`setCurrentCell`) selects it.
- `small_window.SmallWindow(window, change)` tells a window when it is small (under 1150 x 760); a new row of buttons in the editor or roll finder must be folded or
  shortened there too. First sizes of windows go through `window_state.fit_screen`.
- A tick must never change a figure: a kept Who that equals the finder's (`who_auto`) is not a choice (`_yours`), and a plain tick does not rebuild (`_show_ticks`); call `_catch_up` when a choice needs it (the rows are worked out again by themselves, v2.148.5). `_fill` keeps a row's boxes while `_boxes_show` is the same.
- The watcher also makes the backup to the user's folder while the program is closed (v2.150, `watch_backup`, a thread of `phone_door`): reads config.json, only looks whether the program's pipe is there (`is_open`; the word `phone` would switch the page on),
  `backup_folder.wanted`. `back_up` has a lock between programs. Only the program itself backs up by itself (`config.is_the_program`): never open a main window on the real config for longer than a look.
- Busy windows (v2.150): only `background.WorkBar` (`say(text)`, `end()`), `run_blocking_in_thread` (inside the work `step("3 of 12: name")`) and `saying(...)` for work on the window's own thread (a question that may come up inside it goes in `with asking():`). `busy.Pace` works out the time from "n of m" or "%" in the text,
  else from the last times (`data/busy_times.json`); write "step 2 of 4" for unequal steps. No `QProgressDialog` or wait cursor elsewhere (a test looks).
- Kills and falls: list them from `stats_more.happened(rows)`; the initiative order comes from the roll finder's rows (`place`, `order_of`).
- One large model at a time on the graphics card (10 GB; v2.149): every worker that loads one has `@local_model.goes_first` on its `run()`; before starting one ask `_card_busy()` (main window and editor), never only `_audio_worker_running`.
- Speed of the editor (v2.149): the whole program has one event filter, `wheel_guard` (another one costs time at every event: hang it there); rows are built and given back inside `_quiet()`; `_names_for_line(wait=False)` while typing (the index is made on a thread).
- A list kept open beside the program saves only its own changes over what is stored then (`missed_speech.together`, `session_list.marks_together`): the phone may have changed it meanwhile.
- A slow call goes through `background.run_blocking_in_thread`: a nested event loop, so a window opened meanwhile holds its result back; the busy window (0.3 s, whole program) prevents that (v2.143). Fights are put together in one place, `stats_more.fights` (`_whole`).
- `roll_finder.RESULTS_SINCE`: raise it to the new version with every change of what is found or counted, so the Campaign summary offers to work old figures out again.
- Whisper settings (prompt = campaign names only, hotwords off, punctuation hint, faster-whisper 1.2.1) and book-name
  levels: docs/DESIGN_NOTES "Whisper settings in force". Re-test before changing them.
- One home each (v2.148.4): `clock` (how a time is written), `speaker_model` (loads pyannote), `transcript_runs` (the table `transcripts` is only read, for recordings without a version).
- Nothing deleted for good (v2.153): a session or version is written as a copy first (`export_run`), `Database.put_back` brings it back; an older draft never goes over newer work (`_draft_is_older`, `_put_draft_aside`).
- Files are written with `file_names.write_whole` (whole or not at all); `apart` keeps two names from becoming one file.
- Undo in the editor (v2.153): a change that touches who a speaker is keeps `_speakers_before` / `_speakers_after` beside its step; new speaker ids come from `_free_speaker_id`. In the roll finder everything one press does goes in `with self._one_step(label)`.
- The queue gets the recording and the answer passed in; it never selects a row. A new version takes the choices along that belong to Reviewed lines (`reviewed_carry.carried_choices`).
- Did it come out right (v2.156): `came_out` logs what should have come out beside what is read back (`say`, `lines`, `choices`, `PhoneWork`; numbers and fingerprints only, never words), and `tools/check_testing.py` compares them
  (`compare` in testing_checks.json). A new command that saves or changes the user's work calls it, with a test that breaks the program and sees it differ.
- UI: short notes via `notices.notify` / `self._notify` (yellow bar, not pop-ups); colours from `theme.tone`; working
  windows end `__init__` with `window_state.finish(self)` (size and place, a window of its own, note bar).
  A literal `&` on a button, check box or group title is written `&&`.

## Documents and releases

- Tidying and testing: `docs/TIDY_RULES.md` (when code counts as unused, what is kept for later, what is written twice); `tools/tidy_check.py` writes what is new to look at in `docs/TIDY_FOUND.md` (run it first, `--seen` after; it runs `find_unused.py` too). Prompts for a new chat: `docs/PROMPT_TIDY.md`, `docs/PROMPT_TIDY_OVERNIGHT.md`.
- Session status, work in progress and what is next: `docs/SESSION_HANDOFF.md`. Design decisions with evidence:
  `docs/DESIGN_NOTES.md`. To do and done: `docs/Implementations.md`. The user's screen tests: `docs/TESTING_CHECKLIST.md` (open items
  at the top, passed versions under "Done"). What changed per version: `CHANGELOG.md` (project root, beside README and CLAUDE.md) (a "Versions at a glance" list,
  then one section per version). Old developer notes: `docs/HISTORY_ARCHIVE.md` (not normally read).
- Large files here: CHANGELOG, Implementations, TESTING_CHECKLIST, HISTORY_ARCHIVE (read by section).
- One request = one version. `tools/release.py OLD NEW words.json` writes the version, CHANGELOG, README, the user's tests and the handoff entry in one go (see the `release` skill); do not do these by hand.
- `/check-testing` ticks off finished screen tests from the app's log (`tools/check_testing.py`, steps in `docs/testing_checks.json`, results in
  `docs/TEST_RESULTS.json`). A new feature adds its line to that list as well as to TESTING_CHECKLIST, and logs its result with
  `activity_log.result(...)` (never typed text); windows, buttons and menus are logged by themselves (`activity_watch`).
- Releases follow the `release` skill. A release zip **never contains config.json, data/, recordings/, logs/ or book
  folders.**
- `.gitignore` is an allow-list (a new file type must be added to it). The GitHub repository is **public** (the user's choice, 30 Dec 2026): anybody can read what is pushed, its history too. App code,
  tooltips, the README and tests (uploaded since 2026-12-03) must not contain real player or character names or quoted
  session lines: use made-up ones. The same for this PC's Tailscale name and addresses, keys, cookies and e-mail addresses (tests use `example.ts.net`, `100.64.0.x`).

# Compact instructions

When this conversation is compacted (by hand or by itself), keep: what the user asked for in their own words, the established facts (with times, names and figures),
the agreed plans with what is done and what is left, the rules and house rules in force, the user's corrections of Claude, open questions, and the state of tests and commits.
Leave out: command output, code that is in the files, and steps that are finished and committed.

## Working with the user

The general rules (cause first, how changes are shown, data safety, what was not tested) are in the
global `~/.claude/CLAUDE.md`. For this project also: Reviewed segments are never changed by any automatic pass, and
an off-screen run on a database copy is a check, not the user's test.
