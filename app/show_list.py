"""v2.100: what the editor's Show list offers, in groups with a heading. Qt-free.

GROUPS: (heading, ((key, label, tooltip), ...)). The key is what the editor filters by and what the activity log says: never change one.
The group without a heading comes first; the speakers of the session follow under SPEAKERS.
v2.136: the first SHORT groups are the list as it opens; the others come with "More choices"."""

SHORT_LINE_SECONDS = 1.5   # v2.51: most speaker mistakes are on lines shorter than this (measured on reviewed sessions)
SPEAKERS = "One speaker"
SHORT = 3
MORE, FEWER = "▸ More choices…", "▾ Fewer choices"
# v2.106: how "next line" goes through a list. WALKED: every line shown that is not Reviewed yet, in order. TICKED: lists whose lines may be ticked
# already, so a tick does not say that you had a look. Everywhere else the words most likely wrong come first (doubt.check_order).
WALKED = ("voice_key", "voice", "short", "over", "check:rest", "doubt")
TICKED = ("words", "heard", "readings", "readings_key")

GROUPS = (
    ("", (
        ("all", "All segments",
         ""),
        ("marks", "★ Bookmarked lines",
         "Lines you bookmarked with Ctrl+B (press it again on a line to take the bookmark off)."),
    )),
    ("Start here: what matters most", (
        ("voice_key", "⚠ Voice fits nobody well, and it matters",
         "Of the lines whose voice fits nobody well, the ones worth your time: six words or more, a number in them, or a roll or a point of What happened rests "
         "on them. The others are mostly “yeah” and “okay”. About one in four is left. ✓ Right, next (Alt+Enter) ticks a line and plays the next one."),
        ("readings_key", "⚠ Another reading fits better, and it matters",
         "Start here when a whole session is too much to correct: only the lines of “Another reading fits better” where a number, a name or a game word "
         "differs, or that a roll or a point of What happened rests on. The small words elsewhere change nothing in your notes and stats."),
        ("check:first", "① Check first (words most likely wrong)",
         "The third of the lines whose words are most likely wrong. On your Reviewed sessions about half of all the lines you had to correct were among these. "
         "Only lines not yet Reviewed, from Whisper's own certainty about each word; it says nothing about the speaker (Match voices does). Lines you edited "
         "are not shown. Ctrl+J walks only these while this is chosen."),
    )),
    ("To put right", (
        ("unassigned", "Unassigned",
         ""),
        ("dupes", "⚠ Possible duplicates",
         ""),
        ("words", "⚠ Reviewed for the speaker, words probably wrong",
         "Reviewed lines whose words are still Whisper's and are among the 30% it was least sure of: ticked for the speaker, the words perhaps never checked. "
         "Alt+J plays the next one; put it right, or press Alt+Enter when the words are right: it leaves the list."),
        ("heard", "⚠ Reviewed, words as Whisper heard them",
         "Reviewed lines whose words are still exactly what Whisper heard (punctuation and capitals aside): the speaker was checked, the words may not have "
         "been. Put a line right, or press ✓ Right, next when its words are right: it leaves the list."),
    )),
    ("Who speaks", (
        ("voice", "⚠ Voice fits nobody well (Match voices)",
         "After Match voices…: lines not yet Reviewed whose voice was less than 90% like anyone's. Most wrong speakers left are among these, often very short "
         "lines or two people at once."),
        ("short", "⚠ Short lines not yet Reviewed (under 1.5 s)",
         "Lines shorter than 1.5 seconds that are not Reviewed yet. Most wrong speakers are on short lines. Ctrl+J and Ctrl+Enter walk only these while this is "
         "chosen."),
        ("over", "⇄ Talked over (two people at once)",
         "Lines not yet Reviewed where two people talk at once for about a third of the line or more. On your Reviewed sessions the words were wrong here about "
         "half as often again as elsewhere, and the speaker nearly twice as often. Known after Identify speakers or Match voices…. Ctrl+J walks only these "
         "while this is chosen."),
        ("speaker_ids", "All Speaker_## only",
         ""),
        ("role:Unknown", "Unknown speakers",
         ""),
        ("role:Guest", "Guests",
         ""),
        ("role:Background", "Background / non-player",
         ""),
    )),
    ("The words", (
        ("check:next", "② Check next",
         "The next fifth. With ① that found about three quarters of the lines you had to correct. Only lines not yet Reviewed, from Whisper's own certainty "
         "about each word; it says nothing about the speaker (Match voices does). Lines you edited are not shown. Ctrl+J walks only these while this is chosen."),
        ("check:rest", "③ Probably right",
         "The other half: about 1 line in 10 here needed a correction, against 1 in 3 under ①. Only lines not yet Reviewed, from Whisper's own certainty about "
         "each word; it says nothing about the speaker (Match voices does). Lines you edited are not shown. Ctrl+J walks only these while this is chosen."),
        ("doubt", "⚠ Least sure lines (Whisper under 60% sure)",
         "Lines not yet Reviewed whose words Whisper was, on average, less than 60% sure of: where the text is most likely wrong (about 1 line in 10). Edited "
         "lines have lost Whisper's word list and are not shown. Ctrl+J walks only these while this is chosen."),
        ("readings", "⚠ Another reading fits better",
         "Lines where Whisper, listening again (🔊 Other readings), gives other words that clearly fit the sound better. In a stretch that was corrected by "
         "hand, 6 in 10 of these lines were wrong. Alt+J plays the next one; Ctrl+1, 2 or 3 takes a reading; Alt+Enter: the line is right as it is."),
        ("split", "⚠ Possible split sentences (same speaker, with context rows)",
         ""),
    )),
    ("Lines there twice", (
        ("loops", "⚠ Repeating text (possible Whisper loop)",
         "Lines that repeat the same words over and over, and (v2.75) lines that say the same words as a line up to 20 seconds before them. Only shown: nothing "
         "is removed."),
        ("stacked", "⧉ Lines on top of another line",
         "Pairs of lines with (almost) the same start and end time: often a line added or split for talk-over while the line it came from stayed, e.g. "
         "Whisper's original beside your corrected copy. Real talk-over is fine: delete only a leftover. Only shown: nothing is removed."),
    )),
    ("What kind of talk", (
        ("talk:character", "🎭 Said in character",
         "Lines whose Said as column shows this, set by you or guessed (grey)."),
        ("talk:npc", "🗨 The DM as an NPC",
         "Lines whose Said as column shows this, set by you or guessed (grey)."),
        ("talk:narration", "📜 The DM describing",
         "Lines whose Said as column shows this, set by you or guessed (grey)."),
        ("talk:table", "🎲 About the game",
         "Lines whose Said as column shows this, set by you or guessed (grey)."),
        ("talk:chat", "😂 Joking / off topic",
         "Lines whose Said as column shows this, set by you or guessed (grey)."),
    )),
)
