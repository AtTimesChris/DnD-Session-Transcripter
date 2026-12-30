"""A title as the name of a file or folder: the signs Windows does not allow are taken out. Qt-free."""
import re

_NOT_ALLOWED = r'[<>:"/\\|?*\x00-\x1f]'


def clean(text, sign="_", empty="Untitled", together=False):
    """sign: what stands in the place of such a sign; together: one for several in a row; empty: the name when nothing is left."""
    return re.sub(_NOT_ALLOWED + ("+" if together else ""), sign, str(text or "")).strip(" .") or empty
