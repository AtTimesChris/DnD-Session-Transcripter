"""Which tokens DiCoW may never write (Qt- and torch-free)."""
_SIGNS = list('"#()*+/:;<=>@[\\]^_`{|}~「」『』') + "<< >> <<< >>> -- --- -( -[ (' (\" (( )) ((( ))) [[ ]] {{ }} ♪♪ ♪♪♪".split()


def silent_tokens(tokenizer):
    """The task tokens, and signs nobody says aloud, as Whisper itself leaves them out."""
    out = set(range(50258, 50365))   # the moments after them may be written
    for sign in _SIGNS + ["♪", "♩", "♫", "♬"]:
        for s in (sign, " " + sign):
            ids = tokenizer.encode(s, add_special_tokens=False).ids
            if len(ids) == 1:
                out.add(ids[0])
    return sorted(i for i in out if i < 51866)
