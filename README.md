# Local SessionKeeper — v2.148

Local-first Windows desktop application for D&D recording management, transcription, speaker diarization, transcript correction and campaign terminology. Transcription and diarization run locally. No paid API or subscription is required.

## Install
Windows only.

1. Install [Python 3.11 (64-bit)](https://www.python.org/downloads/windows/), keeping the `py` launcher option ticked.
2. On this GitHub page choose **Code → Download ZIP**, then unzip it to a folder you can write to.
3. Double-click `INSTALL.bat`. It needs an internet connection and downloads several GB; with an NVIDIA GPU it also downloads the CUDA runtime (about 850 MB).
4. Double-click `RUN.bat`.

Your settings, database and recordings are created inside that folder on your own PC.

Speaker identification also needs a free Hugging Face account: accept the terms for [pyannote Community-1](https://huggingface.co/pyannote/speaker-diarization-community-1) and create a read token. The app asks for the token the first time.

## v2.148 (current)

- **Play on the PC:** connected, tap 🔊 at the top of a session on the phone and choose This phone or The PC (it names the sound device Windows uses now). Play, Pause, back 10 s, speed and Go on then work the PC's player, and the list on the phone follows.
- It starts on This phone each time. The phone's screen stays on while the PC plays; when the PC does not hear from the phone for 12 seconds it pauses. What you start on the PC yourself is left alone.
- **More works without the PC:** the note is written while you fill in a roll; the lines that belong to it are guessed; what your books say of a creature; a new initiative table; the next attack of matching dice; the question whether a line's speaker changes with Who; a line split with | shows as its parts, and each can be corrected on.
- **Table and Stats without the PC** now have in them what waits on the phone. The PC works them out again when you send.
- **Let the PC listen again** without the PC: it goes on a list. After Send you let the PC listen to each, and choose from what it heard.
- **Missed? on a session taken along** has its list now: in the versions before it was always empty without the PC. Tap ⤓ once more on each session you have on the phone. A roll added from Text takes its line off that list too.
- **Reviewed from the list** (Text): tap ○ beside a line. **Choose lines…** ticks many, or gives them a speaker, in one go and one Undo: tap them, or Fill between, or All in this list.
- **Whose voice it is:** where the PC's Match voices was unsure, the two likeliest people stand under the line; a tap gives the line that speaker and ticks it.
- **One speaker's lines**, or the lines of Nobody: the second list at the top of Text, with how many each has.
- **Speakers…** (Text, connected): who each speaker is, with lines to hear; name one, add a guest, or give all lines of one to somebody else.
- **Not Reviewed** on a line's screen keeps what you changed there; before, it was lost.
- **Still only on the PC:** listening itself, naming a speaker (needs the connection), and reading the whole session for rolls again after lines were changed.
- **Sessions already on the phone:** tap ⤓ once while connected, for the parts above. The sound is not fetched again.
- **Fixed in the editor:** pressing Play just after a session was opened could jump to 0:00 and stop, when the levelled sound came in at that moment.

## v2.124

- **Phone, Table:** every roll of the session in one table: number, who, result, whether it counts and if not why, and ⚑ rows that may be the same roll twice. Tap a row to hear or change it; Back returns to the table.
- **Phone, Stats:** the Session summary's numbers per person; tap a number to see its rolls. Damage to whom, kills and falls.
- **A whole attack inside another one** (phone and PC): the second target of a spell that leaps on keeps its own folder. On the phone: Folder… → Put this whole folder inside, or Add a roll inside this one…. What counts stays the same (11 sessions compared).
- **Lines of a roll:** Possible rolls and Add a roll open with a guess of who asked, what it was for, the damage and what came of it, marked as a guess. Lines of other rolls say so, and the list of parts shows the line each part has now.
- **Fixed on the phone:** Back in Missed? went to the next one. Clearing a search, or going back from a line, went to the start: you now stay at the line you chose, and it is marked. ‹ goes to the roll before. The phone's own back swipe does the same as Back.
- **Quicker phone page:** choosing who or what kind 0.8 → 0.3 s, undo 1.3 → 0.4 s, saving a roll 3.3 → 1.2 s (measured on the PC, a session of 2 h 44); after a tick only the changed rows are sent.

## v2.123

- **The phone page for one device, without a code:** File → Work from your phone… → Who may use it. That device is known by its Tailscale key; every other one is refused.
- **Its icon** on the Home Screen is the program's d20 (add the page to the Home Screen again to get it).
- **Edit, with its lines… (phone):** the whole Add / Edit roll window: damage, target, weapon, result, DC and more, and each line can be given its part (to hit, damage, more damage, target, what came of it). Remove a roll you added; Undo brings it back.
- **Keep listening (phone):** Go on ▶ keeps the session playing, from any roll or line, and the lines follow the sound. Go on from here in Text.
- **Add a line that is missing (phone):** before or after a line, or where the sound was paused.
- **Not a roll… (phone)** asks why (a joke, said again, never rolled…) and picks No roll or Ignore itself; the reason is kept and shown.
- **Initiative (phone):** Folder… → Put the initiative rolls said around it in here.
- **Roll finder:** damage you give a roll stays in that roll's folder when the finder had a row on the same line (it went under the finder's row). What counts is the same: 11 sessions compared, no figure changed. Ctrl+Z brings back a roll you removed.

## v2.122.1

- **v2.122.1, the page could not be opened on the phone (“404 page not found”):** Tailscale's own web mode answered every request with that and never asked the program. The connection is now passed on as it is, with the caller's address, and Tailscale is asked whose
  device it is: still only your account gets in. Switch on now loads the page through Tailscale first and says so when that fails.
- **File → Work from your phone…:** mark rolls and correct lines in the phone's browser. Off until you switch it on. All rolls with folders in folders, possible rolls, a roll of your own on any line, the text (words, speaker,
  Reviewed, split, join, delete), undo, and the sound of any stretch at 0.75 to 2 times the speed.
- **The phone has no rules of its own:** each tap is done by the roll finder and the editor on the PC, so what counts, what a tick ticks and what is saved are the same. A line changed on the PC meanwhile is shown, never overwritten.
- **Private:** the program listens on this PC only; Tailscale passes the page to devices on your own account in your own network, and each phone is paired once with a code. Nothing is put on the internet.
- **Needs** Tailscale on the PC and the phone, the program open and the PC on (a switch keeps it awake). No new package, no INSTALL.

## v2.121

- **Roll finder, a tick only ticks:** it kept the guessed Who as your choice, and that changed what counts (damage taken became damage dealt, and stayed so when the tick was taken off); ticks from before are read right
  too. A tick on a row where no number, pass or fail was said makes it no roll. Initiative has no guessed pass or fail. A tick takes less than 0.1 s (it was 0.8 s).
- **Keys go where you mean them:** after a choice in Selected roll or in the list, the list keeps its place and the next key is a key, not a letter in a Who box. A key on a line of the lines panel no longer
  replaces its words (double-click or F2 to edit). The keys work as soon as the window opens.
- **New keys:** 1 to 9 set who (names and numbers under Selected roll, the DM last), W sets what kind of roll: type a few letters, Enter.
- **Asked for** has DM attack and Damage taken, also on a single row, and a DM attack can be made a player's roll.
- **Play rows by themselves:** a key that brings you to a row plays it from its ask; rows less than two minutes apart are heard in one go. A switch turns it off.
- **Folders in folders:** each person's rolls are ticked by themselves, and an entry counts as checked only when all in it is ticked. “% of the session checked” leaves out what lies between rows more than two minutes apart.
- **Possible rolls:** in time order if you like, and with the rolls of a second reading of the session (a file on this PC) that no row stands for.
- **Score of the roll finder** (`app.roll_eval`): the finder alone, without your corrections, which made every corrected row look right. Wrong Who 11 → 14, wrong kind 6 → 4; found 79 of 88 as before.

## v2.120

- **Roll finder:** a bare number that is called damage just after (“Nine.” … “Nine points of cold damage.”) is that damage, not a roll of nine; “minus two to hit” is a modifier; “you need to get 16”, “if you don't
  beat 16” and “15 or higher” are the number to reach.

## v2.119

- **Roll finder, damage:** when a second hit is announced in the same roll (“Can I still do my off-hand dagger?”, “the one that fails … the one that passes”), its damage counts beside the first; only the last number
  said did. A number that is corrected or added up (“24 damage” … “21 damage”) still replaces the one before.
- “Average is fourteen damage” is no damage.

## v2.118

- **Roll finder, the DM's attacks:** two attacks in one stretch count as two (“19 to hit” and “12 plus 4”; a natural 1, then 21); it was always one, the last number said, even when that was the damage said
  again (“Four damage.” … “Four.”). An attack of the DM that you add by hand takes the place of the found one on that line; both were counted.
- **Re-rolls:** when two other people rolled in between, it is a new round (“We're rolling again?”), so the rolls before it count.

## v2.117

- **Fights tab:** a kill or a fall you chose on a row that repeats another number (“9” … “9”) was missing: 1 of 3 kills showed. Its number still counts once. The list of enemies says who killed them then too.
- **Combat tab, Damage dealt:** no longer lists the DM (329 points in ten sessions), and shows damage with nobody set under (not set), as Stats does. Damage dealt and taken are now the same in both tabs.

## v2.116

- **Roll finder, Who:** “I got five” or “I rolled a 12” is the speaker's roll, whoever asked for it. A number another player says after somebody's ask is their own, unless the words (“you got 15”) or the asker
  saying the same number show that it was read out. “The rabbits need to make a con save”, asked by a player, is rolled by the DM's creatures, not by that player.
- Over ten sessions 15 rolls get another person, each checked against the words. Who you set yourself stays.

## v2.115

- **Summaries, Rolls:** “Do I need to do a wisdom save?” or “Roll initiative.” with no number heard after it was counted as a roll of the one who said it, 79 of 504 in ten sessions. Those now stand in a column of
  their own, **Asked, no number**, and “How much damage?” counts nowhere. A row you ticked, or whose Pass / fail you set, is a roll, and so is an attack whose hit or miss was said.

## v2.114

- **Roll finder, natural 20s and 1s:** “I didn't get a nat 20”, “you need to roll me a nat 20”, “do I get nothing else for nat 20?” and “nat 20 doesn't always mean…” are talk, not rolls. A natural 20 said again
  within 20 seconds (“Nat twenty.” … “Nat twenty? You pass.”) is one, and it is the player's, not the DM's. Two players with a natural 20 each stay two.
- Over ten sessions 19 natural 20s are counted instead of 25: 3 were talk, 3 were said twice.

## v2.113

- **Roll finder:** when the DM and a player say the same number (“That's 10 damage please.” … “That's 10 damage.”), the player's row is the one that counts; it was the first one, and with the DM first the
  damage counted for nobody. A row of the DM whose Who you set yourself stays the one.
- For initiative, saves and checks, two players who each say 17 made two rolls; “I got a 10” is always a roll of the one who says it. Both were folded into the number said before.
- “Don't do less than 3 damage” is no damage.

## v2.112

- **Summaries, Damage taken:** the Stats tab left out every hit the DM rolled for a player's character, and the Combat tab counted a hit again each time its number was said. Over ten sessions Stats said 71
  points and Combat 235; now both say 186, and so do More stats and Fights.
- One line is damage dealt or damage taken, not both: “you take 13 damage” was also counted as dealt by the one who was hit; “it takes two damage”, said by a player, was also counted as taken by them.
- The same number for the same person within 30 seconds is one hit, unless the words say it is another one. Who you set yourself stays as you set it. Damage of the DM with nobody set is not counted for the DM.
- Campaign summary → **↻ Work them out again** brings the older sessions up to date.

## v2.111

- **Campaign summary:** it adds up the figures saved when each session's roll finder was last closed, found by the roll finder of that day. A line at the top now says how many sessions are out of date (saved
  before the roll finder last got better, before you last changed the transcript, or never opened), and **↻ Work them out again** does them all: about four seconds a session, without opening them.
- No transcript and no choice of yours is changed. A session with edits that were not saved is left out and named. When you open a session's roll finder later it still says what is new since you last saw it.
- On a copy of your campaign all ten sessions were out of date (the oldest from 7 December): 266 rows are read differently now, and most rolls that stood under a nameless “Speaker 05” have a person.

## v2.110

- **Session and Campaign summary, damage:** when the last time a damage number was said was a repeat of itself (“21.” … “21 damage.”), that damage was counted nowhere. In ten sessions 17 damage numbers were
  missing, 136 of 1,142 points: **the totals per person go up**. The fault is older than v2.109. Close and open the roll finder of a session once to save its new figures.
- **Editor, lists of doubtful voices:** a click on one of the voice's two guesses (or Alt+Q / Alt+W) goes on to the next line and plays it, as ✓ Right, next does.
- Ctrl+Z takes back that you called a line's words right. Alt+Enter does the same as ✓ Right, next in Reviewed, words as Whisper heard them.
- With Keys follow the sound on, a click on ✓ Right, next or on a voice guess while you typed in another line ticked the line that was playing: it is the line you type in now.
- Asked for, set on the first row of a roll, covers the whole roll again; choices saved while an attack's kind was not known still find their row; the last choice of Match voices respects “Leave lines under 1
  second Unknown”.

## v2.109

- **Roll finder:** a number whose kind nobody said (“17 plus 5.”) becomes an attack when a hit or miss is said in the line or within 8 seconds, or when the roller then names a damage die. The roller's next number
  (“Five plus three.” … “Eight damage?”) is then the damage, no longer a roll of its own. Not after talk of a skill or a save, nor for “if you rolled…”.
- In ten sessions 53 attacks of players are known instead of 38, with 35 hits instead of 21. It is learned mostly from hits that are said out loud, so **hit rates come out high**; attacks you tick are the sure ones.

## v2.108

- **Roll finder, Possible rolls:** rows that are probably no roll are no longer in the way: a number that counts something (“two of them”), a modifier (“plus five”), counting feet, or a number that is in your
  list already. **Show N less likely** brings them back, last, with the reason under Why; nothing is dismissed. In ten sessions 269 rows are left of 498, with all 149 real rolls among them.
- Lines that are the number and little else (“Fifteen.”) come before longer ones. “That is 7 for the first one” is read as 7, not as 1.

## v2.107

- **Correct names…, Tick known mishearings (N):** ticks every shown row that is exactly a spelling you corrected before. On the Reviewed sessions these were right 67 times out of 67 (near misses about half the
  time). Nothing changes until Apply ticked, and Reviewed lines are not ticked.
- **Learn from my edits:** pairs of everyday words that you corrected now and then but left as they were far more often (“you” to “I”) are no longer in the list, so **Tick all** cannot turn them into
  mishearings. A new column says how often a word was left as it was; **Also show everyday words** brings them back.

## v2.106

- **Editor, ✓ Right, next ▶** (beside ▶ Segment): ticks the selected line Reviewed, goes to the next line of the list chosen under Show, and plays it. One click instead of three. Ctrl+Z takes back the tick.
- **Alt+J, Alt+Enter** and the new button go through every line of the voice lists, Short lines, Talked over, Probably right and Least sure lines. They passed over the lines whose words looked fine: a third of
  the list Check session opens first (40 of 126 in Session 8). Check session now begins with the first of them by itself.
- **Reviewed, words as Whisper heard them:** a line leaves the list when you say its words are right, so the list gets shorter while you work. Ctrl+J and Ctrl+Enter did nothing in the lists of lines that are
  ticked already; they work there now.

## v2.105

- **Match voices:** a line whose voice fits nobody for certain kept the speaker of its group, right in about 4 of 10; now it gets the person it sounds most like, right in about 6 of 10. On five Reviewed
  sessions with the ticks taken away, 20 of 100 lines had the wrong speaker afterwards; now 14. That is about 220 lines fewer to put right in a session of 4,000.
- These lines stay a guess: they are not ticked, and **Show → Voice fits nobody well** still lists them. Reviewed lines never change, and the version before is kept.
- **Left alone:** someone you named whose voice was never learned, a big group without a name that sounds like nobody (a new guest: name them in one go), and nobody is brought in who is not in the session.
- It works by itself after Identify speakers. For sessions you have already: main window, **Match voices in every session** (says the numbers first). In the editor's Match voices window it is the last choice of
  the list; that one still starts at 90% sure.

## v2.104.1

- **Main window:** closing the program, or Stop, while a step after Identify speakers runs now names that step (Match voices, Missed speech, Second voices, Other readings) and says what is kept. It always said
  “Speaker identification is running”.

## v2.104

- **Roll finder:** when the DM says which die to roll in a player's attack (“1d10.”), the number the player then says is the player's damage; it was given to the DM. In the eleven sessions five damage
  numbers go from the DM to the player who said them. Choices you made yourself stay as they are.

## v2.103.1

- **Possible rolls, a number said alone:** the DM saying the same number twice no longer counts as “the DM says it back” (it went to the top of the list), and after you dismiss a row, the same number said
  again a moment later no longer takes its place.

## v2.103

- **Roll finder, Possible rolls:** a line that is only a number of 11 to 30 (“22.”), at most half a minute after talk of rolls, is offered too, also when the DM says it; the row says “a number alone, soon
  after talk of rolls”. In Whisper's own text of six sessions these were 27 rows more in all (320 before). As always nothing is added by itself.

## v2.102

- **Audio settings, Other readings:** **Prepare other readings after Identify speakers**, off by default. When it is on, Whisper listens again to every line you did not correct yet as the last step after
  Identify speakers, as Transcript → Prepare other readings… does. So a session left in the queue overnight has its list of lines to look at ready in the morning. About 6 minutes per 1,000 lines on the
  graphics card; the next session in the queue waits for it. No line changes, and a fault in this step does not count against Identify speakers. A campaign can have its own setting.

## v2.101

- **Main window, session list, column Check session:** how many of the six steps are done or good enough and about how many minutes are left, or “✓ good enough”, as Check session in the editor last counted
  it (the day is in the tooltip). “+” means that some steps were not started, so they are not in the minutes. The column appears once Check session was used in the campaign, and sorts like the others.

## v2.100

- **Editor, Show:** the list of 28 choices has headings: Start here: what matters most (the two “and it matters” lists), Who speaks, The words, Lines there twice, What kind of talk, Reviewed: were the words
  checked too?, One speaker. All segments and Bookmarked lines are at the top. Every choice is still there under its old name; a heading cannot be chosen.

## v2.99

- **Main window, Played on:** a session cannot be played after its recording was finished, so a date later than the file's own is marked ⚠. Select the session: the strip under the list says why, and
  **✓ Use (date)** takes the likely day. Nothing is changed by itself. A recording finished after midnight (before 6 in the morning) belongs to the evening before, also where a date is suggested for a
  session that has none. The window of Set played-on date… says when the recording was finished.

## v2.98

- **Editor, Show → ⚠ Voice fits nobody well, and it matters:** of the unsure voices only the lines worth your time: six words or more, a number, or a roll or point rests on them. About one in four is left
  (Session 8: 126 of 552). **Check session** counts these in its first step and names how many short ones it leaves out.

## v2.97.1

Faults in v2.96 and v2.97, found by a reviewer before you had started them:
- **Check session** never says "good enough" too early: a few lines listened to again are not the whole session, and lines with somebody else's voice, or never compared, keep "Who speaks" open. "Good enough"
  holds for what was left when you ticked it: clearly more later opens the step again. An open roll finder gives its figures as they are now, and "Show them" makes the list again. A half-typed time is told.
- **D&D Beyond log:** a roll that is missing from your list is no longer hidden by another roll with the same number (another person and another kind, or damage for a d20 roll).

## v2.97

- **Roll finder → Session summary / Campaign summary, Stats:** a line says per person how many of the rolls behind their numbers you checked ("Rolls you checked ✓: … 12 of 14 · … 4 of 9"), in orange when it
  is under 7 in 10. **Only rolls you ticked ✓** counts just those, also behind a double-click on a number.

## v2.96

- **Editor, ✔ Check session** (first in the Check group): a small window with the six steps in the order that saves most: who speaks, speech without a line, the words that matter, names, rolls, What
  happened. Each says how much is left and about how long it takes, and its button takes you there or starts what has to run first. Tick "Good enough" to leave a step as it is. When all are done it says
  the session is good enough for notes and stats. You need not read every line: what is counted in Session 8 so far is about 75 minutes, not 2,390 lines.

## v2.95.1

Faults in the new parts of v2.92 to v2.95, found by two reviewers before you had started them:
- **Backup folder:** putting the wrongly chosen folder right moves only files the program made; one that is open elsewhere stays and is named, and the rest goes on; never beside a running backup. A folder
  of your own called Backup is no longer taken for the program's, and a No is asked once.
- **Player Assignment:** other names you change under Character sheets… are not undone by Save. Two characters with names alike (Marcus, Marcella) are two. The DM "leads the game" instead of "no character".
- **D&D Beyond log:** a roll that is in your list is recognised there also when the program guessed another person or kind, and the DM's too; it was offered a second time. One row of your list counts as
  one match.
- **Prepare other readings:** a session that fails is named and the others go on. The session being listened to cannot be deleted. Prepared readings are still found after Identify speakers.
- **Editor:** when a save in the background fails, the yellow bar says so.

## v2.95

- **Main window, Transcript → 🔊 Prepare other readings…:** for one or more selected sessions Whisper listens again to every line that still has its own words, so the editor's lists "Another reading fits
  better" are filled when you open them. About 20 minutes a session on the graphics card; you can go on working, and Stop keeps what was heard.
- Whisper's inventions ("Thanks for watching!") are never offered as a reading.
- The speaker's character sheet is now also found when the character is called differently on D&D Beyond than in Campaign names.

## v2.94

- **Editor, Show → ⚠ Another reading fits better, and it matters:** of the lines where another reading clearly fits the sound better, only those where a number, a name or a game word differs, or that a
  roll of your list or a point of What happened rests on. The place to start when a whole session is too much to correct. In the 245 lines of Session 8 listened to so far: 6 of 49.

## v2.93

- **D&D Beyond log:** the session's place in the log is found from the rolls already in your list: two with the same person, kind and total (initiative, for instance) are enough. Until now at least four
  numbers had to fit. The session's date narrows the log down; the file's own clock is not used, because most files carry the time of an export or copy.
- It tells when the session began by the log's clock, and says so when that is another day than the played-on date.
- **Add roll** opened from a roll of the log has the weapon or spell, advantage or disadvantage and a natural 20 or 1 filled in. The character's name from Campaign names is used.

## v2.92

- **Player Assignment** (main window; called People until now): select a player to see the character's D&D Beyond sheet in one line, which character they played in which sessions, and from how many
  transcripts their voice was learned and what that means. Character history and Character sheets open from there.
- **Editor:** one **Save & close** at the end of the row above the lines. Close did the same, because every change is saved as you go. The row under the lines is gone.
- **Every working window has its own d20 icon** (blue T editor, green 20 roll finder, gold Aa Correct names, purple What happened, teal Player Assignment, …) for the taskbar and Alt+Tab.
- **Backup folder:** choosing the program's own `Backup` folder instead of the one above it is noticed; on your yes the files go up to where they belong. One job at a time.
- **The first start of a new version** says that it is making a copy of the database (6 seconds with nothing on the screen until now).

## v2.91.1

Faults in the new parts of v2.88 to v2.91, found by two reviewers before you had started them:
- **People:** saving the list unchanged emptied the character of somebody who is mostly the DM but also plays. Typing a new name that begins like a known one ("Sam" with Samuel in the list) took the known
  one. Another player for a speaker kept the first one's nickname and character. Other names that cannot be kept are now told.
- **Backup folder:** with the NAS gone while the window was open, the backup landed on this PC and was called made. One transcript text open in another program no longer spoils the backup. Never two at once.
- **D&D Beyond log:** a roll you added is not offered again, and a number said once answers for one roll only.
- **Other readings:** Ctrl+1, 2, 3 always change the line the readings are shown for (with "Keys follow the sound" it was the line heard). What was heard is found again in a transcript you never edited.
  Never two Whispers on the graphics card, none beside a recap; closing the editor does not wait for it; a half-typed time no longer blocks it.

## v2.91

- **Roll finder → Possible rolls:** a short line that says a number the way a roll is said ("That's a ten.", "That one is a 15.", "I did 9.") with talk of rolls around it is offered near the top, also
  when nobody asked for the roll, and also when the DM says it (the DM's own numbers were never offered). About 4 more rows a session.

## v2.90

- **Editor, 🔊 Other readings** (in the Check group): while it is on, Whisper listens again to each line by itself, told your campaign's names, the speaker's character sheet and what was said
  just before as you corrected it. It works just ahead of you and shows up to three other readings of the selected line, with the different words in bold. **Ctrl+1, 2 or 3** takes one; one Ctrl+Z
  takes it back. Nothing is changed by itself.
- **Editor, Show → ⚠ Another reading fits better:** the lines where another reading clearly fits the sound better. Alt+J plays the next one; Alt+Enter says the line is right as it is.
- What was heard is kept with the transcript. It needs the graphics card, about a third of a second a line, and steps aside by itself when a transcription, a speaker run or a recap starts.

## v2.89

- **People** (button on the main window, also Campaign → People…): everybody at the table in one list per campaign: player, role, nicknames, the character they play now, the character's other
  names, earlier characters, how many voice samples are learned. It fills itself from your transcripts and Campaign names.
- **Editor, Speakers:** a click on a speaker's Player offers these people; role, nicknames and character come along, never over what you set. Another name can still be typed.
- **Editor, buttons in titled groups:** Play, Times, Show, Edit, Check and Story above; Lines, Speakers and Transcript below, each with its everyday commands as buttons (Unknown speakers, Correct names,
  Re-transcribe range and Second voices are out of the menus) and the rarer ones under its title.

## v2.88

- **File → Backup folder…**: backups in a folder of your choice, for instance on a NAS: the whole database as a zip that is read back and compared, the settings, and the newest transcript of
  every session as a text file. Now, or once a day by itself. Kept: the newest 7, one a week for 8 weeks, one a month for good. The database copies on this PC can be moved there.
- **Roll finder → Possible rolls → D&D Beyond log…**: reads the game log of your campaign with your connected account and finds its rolls in the session by their numbers. A roll that was said
  but is not in your list comes first, with who and what filled in. Rolls nobody said (perhaps only tries) are only listed. Nothing is counted by itself.
- **Open dropdown lists** are as wide as their longest choice, in every window; the closed list keeps its width.
- **Possible rolls:** the same number heard twice within 10 seconds is offered once, and a dismissed number does not come back after listening again.

## v2.87

- **Queue → Pack older copies…**: the copies kept while you edit (1.2 of your 1.76 GB) are packed to about a sixth. A backup first, all or none, every copy compared after packing. The transcripts,
  also the versions with other settings, stay as they are. New copies are packed from now on.
- **Editor, Show → ⚠ Reviewed for the speaker, words probably wrong:** ticked lines whose words are still Whisper's and are among the 30% it doubts most. Alt+J plays the next one, Alt+Enter says its words are right.

## v2.86

What happened → **Recap from kept points…**: a small language model on this PC chooses about twelve of the points you kept and puts them in the past tense. The app starts the model itself and closes it afterwards; nothing leaves the PC. Each sentence shows the time of its point, can be played, changed or removed, and the recap goes in the Obsidian session note only when you tick that. It needs `llama-server.exe` (llama.cpp) and a model file (`*.gguf`) in the folder `overnight-models` beside the program (`local_model_folder` in config.json), or LM Studio / Ollama with its server on.

## v2.85

Editor: **Alt+J** goes to the next line whose words are most likely wrong, plays it and puts the cursor before the word Whisper was least sure of; **Alt+Enter** ticks the line Reviewed first. Ctrl+Z takes back the last tick also when the cursor stands in a line's text.

## v2.84.1

Faults found by a review of v2.84: Ctrl+Z in the roll finder takes back the last choice, not an older one; many rows ticked or changed at once are saved in one go; the Campaign summary counts a session transcribed twice once; the asks list and the summary close with the roll finder; editor rows are as high as their text while scrolling.

## v2.84

The windows open faster and show far more lines (the panel under the transcript folds away), the review keys can follow the line you hear, Missed speech can add lines and match their voices, the roll finder reads more skill check numbers, the Session summary has a Fights tab, several rolls can be changed at once with one undo, the Campaign summary shows the sessions side by side, and the Quests window brings news of your quests from the points you kept. Details in CHANGELOG.md.

## v2.83

What happened: each session as points in order with who did what, which you keep, put right or dismiss; kept points go into the Obsidian session note and a "Story so far" note. Points come from the transcript, from an AI's answer you load from a file, or from a small language model running on the same PC (optional). Match voices can go through one player at a time and runs by itself after speaker identification. Missed speech finds talk the transcript has no line for. New filters list the lines whose words are most likely wrong first, and the lines where people talk over each other. Second voices (optional, a 3.8 GB model downloaded after you say yes) offers what someone said while another person was talking; it uses [DiCoW](https://huggingface.co/BUT-FIT/DiCoW_v3_2) by BUT Speech@FIT (CC BY 4.0). A second start of the app brings the open one to the front, and a damaged recording says why. Details in CHANGELOG.md.

## v2.82

The editor no longer pauses after you stop typing on a long session. The party's level can be set per session, so older sessions use the right character sheet. Audio settings can be kept per campaign. The roll finder finds more rolls (76 of 88 known ones, was 71) and no longer reads item descriptions or counted movement as rolls. Match voices (editor, Speakers) names each line's speaker from its own sound, learnt from your Reviewed lines, and shows the changes before making them. Possible rolls can listen again for numbers Whisper never wrote, and `python -m app.transcript_eval` scores each transcription against your Reviewed text. Session notes get "From last time" and the length of fights, and the export adds a People and places note. Safety: a database copy before each new version and before runs (newest 3 kept), a database check at start, Windows kept awake during long runs and a note when disk space is low. Details in CHANGELOG.md.

## v2.81.2

Character history names custom backgrounds, works out how often features can be used, and lists class features, feats, actions and item charges; the session note gives damage its own heading.

## v2.81.1

Character history shows spell slots and used-up items correctly, and the log records what is done in the program (windows, buttons, choices and results; never typed text).

## v2.81

Every D&D Beyond refresh now keeps the whole character; Character history shows inventory and money, features and uses, spells and slots, and the description and notes for each kept version, and can save a character file.

## v2.80.3

A filter for lines lying on top of another line (leftovers of a split or added line) and 📜 narration in Said as. v2.80.2 made the editor close faster and the database was thinned from 5.3 to 1.4 GB.

## v2.80.2

Speed fixes from a full check: the editor closes faster on long-edited transcripts. v2.80.1 fixed pinning to the taskbar (run MAKE_SHORTCUT.bat again) and added a d20 icon.

## v2.80.1

Pinning to the taskbar now works (run MAKE_SHORTCUT.bat again), and the app has a d20 icon. v2.80 added inspiration, level-ups and time in the game to the session note, a chance of success in the roll finder and a text size setting (View menu).

## v2.80

More of the open items from the implementations list (see CHANGELOG v2.80).

## v2.79

More of the open items from the implementations list (see CHANGELOG v2.79).

## v2.78

More of the open items from the implementations list (see CHANGELOG v2.78).

## v2.77

More of the open items from the implementations list (see CHANGELOG v2.77).

## v2.76

In the roll finder, an ask with no number can be linked to the number said later (right-click → Link a number said later…). The {initial} question opens on the usual person every time, and a sheet saved after the session no longer carries a warning.

## v2.75

Death saves counted per fall, speaking time and "To remember" lines in the Obsidian session note, bookmarks in the editor (Ctrl+B), Reviewed for a run of lines by one speaker (Ctrl+Shift+Enter), lines said again word for word in the loop filter, and open asks in the roll finder.

## v2.74

Fixes from the v2.73 tests (Add roll lines far from the roll, Possible rolls, speaker identification on Session 4), Tab between lines in the editor, remembered initials, notes that stay until clicked, the log cut by size, and the roll finder scored by RUN_TESTS.

## v2.73

A transcription is no longer stopped by a checkpoint file Windows would not replace, and failures say why. Edit roll keeps everything you enter. Possible rolls says what each roll probably is and offers healing that was never said aloud as an estimate, counted apart. The Session summary's Stats can be shown in parts or with characters across the top. Quotes are credited to the character or the player, transcript notes take the session title, and Queue → Free disk space… clears the app's listening copies.

## v2.72

The Session summary is in tabs and no longer blocks other windows; more awards; who was healed is tracked. Quotes can be several lines and are suggested by kind. The editor and roll finder go much narrower, and scrolling no longer stalls. The Obsidian export writes a session note whose generated parts refresh while your own writing stays.

## v2.71

Notable quotes: keep a line as a quote from the editor (Ctrl+Shift+Q) with a note, and work through a ranked list of suggested quotes in the Quotes window. Kept quotes copy out as text for the session note.

## v2.70

The Session summary makes achievements from the rolls you ticked (natural 20s, biggest hit, killing blows, healing and more) and shows each character's luck from the d20 faces that were said, with how much is just chance.

## v2.69

The roll finder has What you corrected…: your choices in a session grouped by what the finder got wrong, biggest group first, to copy into notes. Healing given as "N points of HP" is found.

## v2.68

Fixes from the screen tests of v2.66 and v2.67: a busy window that stayed open after quick work, fold titles, rows as tall as their text, Suggested ranges beside the editor, two rolls added on one ask. The playback bar has Start here / End here again, the session list sorts by a column title, and the roll finder's details show every field.

## v2.67

Every Whisper run is told the language (English; Audio settings → Language). The selected session is a strip under the list, with the file's date offered as the played-on date. The editor has one transport bar, folding lower panels and a tools strip with live counts; the roll finder has a short list on the left and the selected roll's details and lines on the right, a taller timeline, and Possible rolls… for numbers it did not take. Correct names leaves ordinary words alone; Campaign names has three menus and Merge near-duplicates…. Details in CHANGELOG.md.

## v2.66

The main window shows where each session is: a short title (Rename session…), the day it was played, and three progress bars (speakers reviewed, gaps checked in Suggested ranges, rolls checked in the roll finder). A Selected session panel beside the list has the session's details and its buttons; the processing queue folds to one line while nothing runs. Re-transcribing a short stretch keeps the transcript's language, and closing the editor no longer stutters when nothing changed. Details in CHANGELOG.md.

## v2.65

Fixes from your screen tests (the Review duplicates crash, Booming Blade read as the weapon's attack, damage rows' Asked for, Pass / fail set on a folder row) and the Add roll window's new types: saving throw, concentration save (DC from the damage), death save, initiative order and extra damage such as Sneak Attack; Found is taken from the "found" line. Voiceprints are saved from your Reviewed lines when the editor closes (after one more speaker identification run per session). The roll finder gains search (Ctrl+F), go to a time (Ctrl+G, also in the editor), undo of your last change (Ctrl+Z), grouping rows, a progress bar, hidden columns, text size and a fold-away help; both windows reopen where you left them. New: 🔎 Search transcripts (Ctrl+Shift+F) finds words in every transcript of the campaign and opens the editor at the line. Before that, v2.64: Remove speaker…, Review duplicates…, Unknown speakers…, No rolls up to here and the session timeline. Details in CHANGELOG.md.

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
