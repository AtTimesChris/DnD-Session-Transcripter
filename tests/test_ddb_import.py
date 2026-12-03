from app.ddb_import import clean_public_name_from_html

def test_generic_title_rejected_and_character_name_selected():
    html = "<meta property=\"og:title\" content=\"D&amp;D Beyond Character Sheet\"><script type=\"application/ld+json\">{\"characterName\":\"Wobbin Burrowfoot\"}</script>"
    assert clean_public_name_from_html(html) == "Wobbin Burrowfoot"

def test_generic_title_not_accepted():
    import pytest
    html = "<title>D&amp;D Beyond Character Sheet</title>"
    with pytest.raises(RuntimeError):
        clean_public_name_from_html(html)
