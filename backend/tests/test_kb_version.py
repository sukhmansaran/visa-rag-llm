"""Page versions for evaluations (app/services/kb_version.py): the pure parts; snapshot() needs the database."""

from app.services import kb_version


def test_cited_urls_are_matched_to_pages_without_fragments_or_trailing_slashes():
    snap = {"https://www.canada.ca/work.html": "h1"}
    assert kb_version.versions_of(["https://www.canada.ca/work.html#hours", "https://www.canada.ca/work.html/",
                                   "https://example.org/gone", ""], snap) == {
        "https://example.org/gone": "missing", "https://www.canada.ca/work.html": "h1"}


def test_changed_lists_edited_added_and_removed_pages():
    before = {"a": "1", "b": "2", "c": "3"}
    after = {"a": "1", "b": "9", "d": "4"}
    assert kb_version.changed(before, after) == ["b", "c", "d"]
    assert kb_version.changed(before, dict(before)) == []


def test_the_fingerprint_changes_with_any_page_and_ignores_order():
    a = kb_version.fingerprint({"x": "1", "y": "2"})
    assert a == kb_version.fingerprint({"y": "2", "x": "1"})
    assert a != kb_version.fingerprint({"x": "1", "y": "3"}) and len(a) == 12
