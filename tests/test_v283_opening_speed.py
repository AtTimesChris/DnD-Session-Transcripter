"""v2.83: the book word counts must use an index: without it they read every book name (97,000) for each book."""
from app.database import Database


def test_book_word_counts_use_the_index(tmp_path):
    db = Database(tmp_path / "t.sqlite3")
    for extra in ("", " AND rt.approved_for_whisper=1"):
        plan = " ".join(str(r[3]) for r in db.conn.execute(
            "EXPLAIN QUERY PLAN SELECT rs.id, (SELECT COUNT(*) FROM reference_terms rt WHERE rt.source_id=rs.id" + extra + ") "
            "FROM reference_sources rs WHERE rs.campaign_id='x'"))
        assert "COVERING INDEX idx_reference_terms_source" in plan
