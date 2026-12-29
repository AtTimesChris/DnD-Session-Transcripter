"""v2.135: a character file saved from Character history ("Save full character file…") read back in, without D&D Beyond. Qt-free.

The file is the whole answer D&D Beyond gave for one character. Read back it becomes a dated version in Character history, with the day it was
saved, so an old file never takes the place of a newer sheet; and the character in Campaign names is linked with it when it had no sheet."""
import json
import re
from datetime import date, datetime
from pathlib import Path

URL = "https://www.dndbeyond.com/characters/{}"
NOT_ONE = "This is not a character file of D&D Beyond (the one that Character history → Save full character file… writes)."


def _day(text):
    try:
        day = date.fromisoformat(str(text)[:10])
    except ValueError:
        return ""
    return day.isoformat() if day <= date.today() else ""


def read(path):
    """{"id", "name", "url", "day", "summary", "payload"}. day: from the file's name, else when the character was last changed, else today."""
    from .ddb_character import summarize
    p = Path(path)
    try:
        payload = json.loads(p.read_text(encoding="utf-8-sig"))
    except (ValueError, UnicodeError):
        raise ValueError(NOT_ONE) from None
    data = payload.get("data") if isinstance(payload, dict) and isinstance(payload.get("data"), dict) else payload
    if not isinstance(data, dict) or not str(data.get("id") or "").isdigit() or not str(data.get("name") or "").strip() or not isinstance(data.get("classes"), list):
        raise ValueError(NOT_ONE)
    try:
        summary = summarize(payload)
    except Exception as exc:
        raise ValueError(f"The character in this file could not be read ({exc}).") from exc
    named = re.findall(r"\d{4}-\d{2}-\d{2}", p.stem)
    day = next((d for d in map(_day, reversed(named)) if d), "") or _day(data.get("dateModified")) or date.today().isoformat()
    return {"id": str(data["id"]), "name": str(data["name"]).strip(), "url": URL.format(data["id"]), "day": day, "summary": summary, "payload": payload}


def _linked(entry):
    from .ddb_import import character_id_from_url
    try:
        return character_id_from_url(entry["source_url"])
    except ValueError:
        return ""


def whose(db, campaign_id, file):
    """The character in Campaign names this file belongs to: the one with this sheet, else the one with this name, else the file's own name."""
    entries = db.campaign_dictionary_entries(campaign_id)
    for e in entries:
        if _linked(e) == file["id"]:
            return str(e["canonical_name"])
    return next((str(e["canonical_name"]) for e in entries if str(e["canonical_name"]).casefold() == file["name"].casefold()), file["name"])


def other_sheet(db, campaign_id, file, character):
    """The link of another sheet this character has already, or ""."""
    e = next((e for e in db.campaign_dictionary_entries(campaign_id) if str(e["canonical_name"]).casefold() == character.casefold()), None)
    return str(e["source_url"]) if e and _linked(e) not in ("", file["id"]) else ""


def keep(db, campaign_id, file, character, day=""):
    """Keep the file as a version of this character. True when it is a new version, False when the same sheet was kept already."""
    now = datetime.now().astimezone()
    day = _day(day) or file["day"]
    stamp = now.isoformat(timespec="seconds") if day == now.date().isoformat() else f"{day}T12:00:00+00:00"
    db.link_character_sheet(campaign_id, character.strip(), file["url"])
    return db.save_character_snapshot(campaign_id, file["id"], file["url"], file["summary"], file["payload"], when=stamp)
