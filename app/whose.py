"""Whose row it is, for the rows of the roll finder (they have a type) and of the roll log (they have a kind). Qt-free.

"" when nobody is set: what is shown then ("(not set)", "DM") is for who shows it. (roll_eval puts the player first, on purpose.)"""


def by(row):
    """Who made the roll: the character, else the player."""
    return row.get("character") or row.get("player") or ""


def whose(row):
    """Who the row is about: the one hit for damage taken, else who made the roll."""
    return (row.get("target") or "") if "taken" in (row.get("kind"), row.get("type")) else by(row)
