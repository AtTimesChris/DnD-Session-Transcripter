"""v2.82 (N125): python -m app.roll_eval --history lists the saved counts side by side."""
import json
import os
import time

from app.roll_eval import history, history_text


def test_saved_counts_side_by_side(tmp_path):
    for n, (name, found) in enumerate((("v1", 60), ("v2", 66))):
        p = tmp_path / f"{name}.json"
        p.write_text(json.dumps({"TOTAL": {"answers": 80, "found": found, "not a roll": 3, "wrong who": 2, "wrong kind": 1}}))
        os.utime(p, (time.time() - 100 + n, time.time() - 100 + n))
    (tmp_path / "broken.json").write_text("{")
    rows = history(str(tmp_path))
    assert [r[:3] for r in rows] == [("v1", 80, 60), ("v2", 80, 66)]
    text = history_text(rows)
    assert "60/80" in text and text.index("v1") < text.index("v2")
    assert history_text([]).startswith("No saved counts")
