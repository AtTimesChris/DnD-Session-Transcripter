"""Whether two words are the same word, for everything that compares what was written with what was heard. Qt-free."""
import re

_NOT_IN_A_WORD = re.compile(r"[^\w']+")


def plain(word):
    """The word without capitals and signs, a curly apostrophe written straight; a letter with an accent is a letter."""
    return _NOT_IN_A_WORD.sub("", str(word or "").casefold().replace("\u2019", "'"))
