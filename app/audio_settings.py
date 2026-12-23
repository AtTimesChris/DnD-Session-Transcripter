from PySide6.QtWidgets import (QDialog, QVBoxLayout, QFormLayout, QComboBox, QCheckBox,
                               QDialogButtonBox, QLabel, QSpinBox, QDoubleSpinBox)

class AudioSettingsDialog(QDialog):
    def __init__(self, config, parent=None, campaign="", own=None):
        """config: the shared settings; campaign: the open campaign's name; own: what it keeps for itself (v2.82)."""
        super().__init__(parent)
        self.shared = dict(config); config = {**config, **(own or {})}
        self.setWindowTitle("Audio processing settings")
        self.setMinimumWidth(430); self.setMaximumWidth(760)
        self.config = dict(config)
        layout = QVBoxLayout(self)
        info = QLabel("Choose a Whisper model and processing device. GPU mode requires a compatible CUDA/CTranslate2 setup.")
        info.setWordWrap(True)
        layout.addWidget(info)
        # v2.82 (N170): the table, the language and how Whisper is guided can differ per campaign
        self.campaign_only = QCheckBox(f"Keep the settings marked ◆ for “{campaign}” only".replace("&", "&&"))
        self.campaign_only.setToolTip("Ticked: the ◆ settings are used for this campaign's sessions only, and the other campaigns keep "
                                      "theirs. Unticked: this campaign uses the shared settings, which are shown here again.\n"
                                      "The model, the devices and levelling are always shared.")
        self.campaign_only.setChecked(bool(own)); self.campaign_only.setVisible(bool(campaign))
        self.campaign_only.toggled.connect(lambda on: None if on else self._show_settings(self.shared))
        layout.addWidget(self.campaign_only)
        form = QFormLayout()
        self.model = QComboBox(); self.model.addItems(["small", "medium", "large-v3"])
        self.model.setCurrentText(config.get("whisper_model", "large-v3"))
        self.device = QComboBox(); self.device.addItems(["cpu", "cuda"])
        self.device.setCurrentText(config.get("whisper_device", "cpu"))
        self.compute = QComboBox()
        self.device.currentTextChanged.connect(self._device_changed)
        self._device_changed(self.device.currentText())
        preferred = config.get("whisper_compute_type", "int8" if self.device.currentText()=="cpu" else "float16")
        if self.compute.findText(preferred) >= 0: self.compute.setCurrentText(preferred)
        self.diarization_device = QComboBox(); self.diarization_device.addItems(["cpu", "cuda"])
        self.diarization_device.setCurrentText(config.get("diarization_device", "cuda"))
        self.min_speakers = QSpinBox(); self.min_speakers.setRange(1, 20); self.min_speakers.setValue(int(config.get("diarization_min_speakers", 5)))
        self.use_context = QCheckBox("Use campaign notes and approved names as vocabulary")
        self.use_context.setToolTip("Off by default. Gives Whisper the canonical spellings of your ticked campaign names as a starting prompt. "
                                    "With the settings this app uses, the prompt only affects the first 30 seconds of a recording, so it helps little with names; "
                                    "in a full-session test it did not lose speech. Fix names afterwards with Learn from my edits / vocabulary suggestions.")
        self.use_context.setChecked(config.get("use_campaign_context", False))
        self.level_audio = QCheckBox("Level quiet audio (recommended)")
        self.level_audio.setChecked(bool(config.get("audio_normalise_loudness", True)))
        self.level_audio.setToolTip("Lifts quiet passages (up to +20 dB) and removes low rumble, on a temporary copy. Your recording is never changed. "
                                    "Turn off to compare, or if a recording is already evenly loud, or if levelling makes table noise in quiet gaps turn into invented text. "
                                    "Changing this re-prepares the audio the next time you transcribe; existing transcripts are untouched.")
        self.hotwords = QCheckBox("Also send names as hotwords on every window")
        self.hotwords.setChecked(bool(config.get("whisper_use_hotwords", False)))
        self.hotwords.setToolTip("Not recommended. Hotwords are repeated to Whisper before every 30-second window (only when Campaign context is on). "
                                 "In a full-session test they made Whisper loop on names (\"Gleam, Gleam, Gleam...\") and lose about 11 whole "
                                 "30-second stretches of speech, including crosstalk; with hotwords off, none were lost. Off by default.")
        self.style_hint = QCheckBox("Punctuation style hint (recommended)")
        self.style_hint.setChecked(bool(config.get("whisper_style_hint", True)))
        self.style_hint.setToolTip("Gives Whisper one short, ordinary punctuated sentence (no names) before every 30-second window, "
                                   "so it keeps writing full, punctuated sentences instead of cutting after almost every phrase. "
                                   "In a full-session test it removed all mid-sentence one-word segments without losing speech. "
                                   "The sentence itself never appears in the transcript. If Hotwords are on (with Campaign context), "
                                   "they take this slot instead. Affects new transcriptions only.")
        self.share_voices = QCheckBox("Reuse learned voices from my other campaigns")
        self.share_voices.setChecked(bool(config.get("voiceprints_share_across_campaigns", True)))
        self.share_voices.setToolTip("Voices you confirmed in one campaign help identify the same players in another. Only players whose name appears in this campaign are used; in a new campaign where nobody is named yet, everyone's learned voice is tried. Different microphones or rooms make matches less reliable, and matches are listed for you to spot-check.")
        # v2.77 (N20): very short lines are where most wrong speakers are; leave them Unknown instead of guessing
        self.short_unknown = QCheckBox("Leave lines under 1 second Unknown")
        self.short_unknown.setChecked(float(config.get("diarization_short_unknown_seconds", 0) or 0) > 0)
        self.short_unknown.setToolTip("Identify speakers leaves lines shorter than 1 second (\"Yeah\", \"Okay\") with no speaker "
                                      "instead of guessing, so fewer lines have the wrong speaker. Reviewed lines are never "
                                      "changed. Show → Short lines not yet Reviewed lists them to set by ear. Off by default.")
        # v2.83: Match voices by itself once Identify speakers is done
        self.match_after = QCheckBox("Match voices after Identify speakers (recommended)")
        self.match_after.setChecked(bool(config.get("match_voices_after_identify", True)))
        self.match_after.setToolTip("When Identify speakers has finished, each line not yet Reviewed is compared with the voices of your Reviewed lines (this and other "
                                    "sessions) and gets the person it sounds like. Where the voice is under 90% sure that is a guess: the editor lists those lines under "
                                    "Show → Voice fits nobody well. On five Reviewed sessions with the ticks taken away, 86 of 100 lines had the right speaker afterwards. Reviewed lines are never changed, changed lines are not ticked, and the version "
                                    "before it is kept in the edit history. It takes about a minute more.")
        self.missed_after = QCheckBox("Listen for missed speech after Identify speakers")
        self.missed_after.setChecked(bool(config.get("missed_speech_after_identify", True)))
        self.missed_after.setToolTip("When Identify speakers has finished, Whisper listens once more to the short stretches where someone talks and the transcript has no "
                                     "line. Nothing is added by itself: the editor's Missed speech… lists what it heard, ready to tick. It takes about two minutes more.")
        self.readings_after = QCheckBox("Prepare other readings after Identify speakers")   # v2.102
        self.readings_after.setChecked(bool(config.get("readings_after_identify", False)))
        self.readings_after.setToolTip("As the last step after Identify speakers, Whisper listens again to every line you did not correct yet, as Transcript → Prepare other readings… does. Nothing "
                                       "in the transcript changes; in the editor, Show → “Another reading fits better, and it matters” is then ready at once. It takes about 6 minutes per 1,000 lines on "
                                       "the graphics card, and the next session in the queue waits for it. Stop keeps what was heard. Needs Whisper on cuda. Off by default.")
        self.vad = QDoubleSpinBox(); self.vad.setRange(0.0, 0.9); self.vad.setSingleStep(0.05); self.vad.setDecimals(2)
        self.vad.setValue(float(config.get("whisper_vad_threshold", 0.4)))
        self.vad.setToolTip("Speech-detection threshold. Lower keeps quieter speech (0.4 default here, library default 0.5). Raise it if you see invented text in silent stretches. 0 = library default.")
        # v2.67: every Whisper run (full, re-transcribe, Alternatives) is told the language
        self.language = QComboBox(); self.language.addItem("English (default)", "en"); self.language.addItem("Detect", "detect")
        self.language.setCurrentIndex(1 if str(config.get("whisper_language", "en")).lower() in ("detect", "auto") else 0)
        self.language.setToolTip("English: Whisper is told the sessions are in English (recommended). Detect: Whisper guesses "
                                 "the language from the audio; a short re-transcribed clip could then come back in German.")
        form.addRow("◆ Language", self.language)
        form.addRow("Whisper model", self.model)
        form.addRow("Device", self.device)
        form.addRow("Compute type", self.compute)
        form.addRow("Speaker identification device", self.diarization_device)
        form.addRow("◆ Minimum speakers", self.min_speakers)
        form.addRow("◆ Campaign context", self.use_context)
        form.addRow("Audio levelling", self.level_audio)
        form.addRow("◆ Punctuation", self.style_hint)
        form.addRow("◆ Hotwords", self.hotwords)
        form.addRow("◆ Learned voices", self.share_voices)
        form.addRow("◆ Short lines", self.short_unknown)
        form.addRow("◆ Voices", self.match_after)
        form.addRow("◆ Missed speech", self.missed_after)
        form.addRow("◆ Other readings", self.readings_after)
        form.addRow("◆ Speech detection threshold", self.vad)
        layout.addLayout(form)
        # v2.67: what is set now, so the advice below can be compared with it
        self.current_note = QLabel(); self.current_note.setWordWrap(True); layout.addWidget(self.current_note)
        for box in (self.model, self.device, self.compute):
            box.currentTextChanged.connect(self._update_current_note)
        self._update_current_note()
        note = QLabel("Best accuracy: large-v3 + CUDA + float16. If VRAM is tight, try int8_float16. CPU + int8 works without CUDA. "
                      "Levelling lifts quiet speech before transcription and speaker identification (your recording is never changed). "
                      "Learned voices are matched by player name. Speaker identification runs as a separate stage; do not run it at the same time as transcription.")
        note.setWordWrap(True); layout.addWidget(note)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _show_settings(self, config):
        """The ◆ settings as these values say (the window's own fields only; nothing is saved)."""
        self.language.setCurrentIndex(1 if str(config.get("whisper_language", "en")).lower() in ("detect", "auto") else 0)
        self.min_speakers.setValue(int(config.get("diarization_min_speakers", 5)))
        self.use_context.setChecked(bool(config.get("use_campaign_context", False)))
        self.style_hint.setChecked(bool(config.get("whisper_style_hint", True)))
        self.hotwords.setChecked(bool(config.get("whisper_use_hotwords", False)))
        self.share_voices.setChecked(bool(config.get("voiceprints_share_across_campaigns", True)))
        self.short_unknown.setChecked(float(config.get("diarization_short_unknown_seconds", 0) or 0) > 0)
        self.match_after.setChecked(bool(config.get("match_voices_after_identify", True)))
        self.missed_after.setChecked(bool(config.get("missed_speech_after_identify", True)))
        self.readings_after.setChecked(bool(config.get("readings_after_identify", False)))
        self.vad.setValue(float(config.get("whisper_vad_threshold", 0.4)))

    def _update_current_note(self, *_):
        model, device, compute = self.model.currentText(), self.device.currentText(), self.compute.currentText()
        best = model == "large-v3" and device == "cuda" and compute == "float16"
        self.current_note.setText(f"Set now: {model} · {device} · {compute}" + (" (the most accurate choice)." if best else
                                  " (" + ("float16 is a little more accurate if your graphics card has the memory)." if device == "cuda"
                                          and compute != "float16" else "large-v3 on CUDA is the most accurate).")))

    def _device_changed(self, device):
        current = self.compute.currentText() if hasattr(self, "compute") else ""
        self.compute.blockSignals(True)
        self.compute.clear()
        self.compute.addItems(["int8", "float32"] if device == "cpu" else ["float16", "int8_float16", "int8"])
        if self.compute.findText(current) >= 0: self.compute.setCurrentText(current)
        self.compute.blockSignals(False)

    def values(self):
        return {"whisper_language": self.language.currentData(),
                "whisper_model": self.model.currentText(),
                "whisper_device": self.device.currentText(),
                "whisper_compute_type": self.compute.currentText(),
                "diarization_device": self.diarization_device.currentText(),
                "diarization_min_speakers": self.min_speakers.value(),
                "use_campaign_context": self.use_context.isChecked(),
                "audio_normalise_loudness": self.level_audio.isChecked(),
                "voiceprints_share_across_campaigns": self.share_voices.isChecked(),
                "diarization_short_unknown_seconds": 1.0 if self.short_unknown.isChecked() else 0,
                "match_voices_after_identify": self.match_after.isChecked(),
                "missed_speech_after_identify": self.missed_after.isChecked(),
                "readings_after_identify": self.readings_after.isChecked(),
                "whisper_use_hotwords": self.hotwords.isChecked(),
                "whisper_style_hint": self.style_hint.isChecked(),
                "whisper_vad_threshold": self.vad.value()}
