"""v2.82: a transcript's JSON made and read in small pieces (Qt-free).

Python runs one thread at a time, and json.dumps / json.loads of one big text never lets another thread in. The editor's
background save did that with the whole transcript, so the window still froze for about 0.1 s twice after every pause in
typing. In pieces, the window gets its turn in between. The text is exactly what json.dumps makes."""
import json

_DECODER = json.JSONDecoder()
_SPACE = " \t\n\r"


def dumps_list(items, size=40):
    """json.dumps(items, ensure_ascii=False), made `size` entries at a time."""
    items = list(items or [])
    return "[" + ", ".join(json.dumps(items[i:i + size], ensure_ascii=False)[1:-1] for i in range(0, len(items), size)) + "]"


def loads_list(text):
    """json.loads for a list, read one entry at a time. Anything unexpected goes to json.loads (its answer or its error)."""
    text = text or "[]"
    out, n, end = [], 0, len(text)

    def skip(n):
        while n < end and text[n] in _SPACE:
            n += 1
        return n
    n = skip(n)
    if n >= end or text[n] != "[":
        return json.loads(text)
    n = skip(n + 1)
    if n < end and text[n] == "]" and skip(n + 1) == end:
        return out
    try:
        while True:
            value, n = _DECODER.raw_decode(text, n)
            out.append(value)
            n = skip(n)
            if text[n] == "]" and skip(n + 1) == end:
                return out
            if text[n] != ",":
                return json.loads(text)
            n = skip(n + 1)
    except (ValueError, IndexError):
        return json.loads(text)


def draft_text(payload, segments_json):
    """The draft file: the same content as json.dumps(payload), with the segments already made."""
    parts = [json.dumps(k) + ": " + (segments_json if k == "segments" else json.dumps(v, ensure_ascii=False)) for k, v in payload.items()]
    return "{" + ", ".join(parts) + "}"
