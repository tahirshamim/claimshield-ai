from claimshield.ui import find_spans, highlight_html, pakistan_time


def test_quote_is_marked_across_different_spacing_and_case():
    html = highlight_html("Dx:  Acute   Appendicitis today", ["acute appendicitis"])
    assert "<mark>Acute   Appendicitis</mark>" in html


def test_quote_over_two_lines_is_marked_on_both():
    html = highlight_html("one two\nthree four", ["two three"])
    assert "<mark>two</mark>" in html and "<mark>three</mark>" in html


def test_document_html_is_escaped_inside_and_outside_marks():
    html = highlight_html("<script>x</script> <b>fever</b>", ["<b>fever</b>"])
    assert "<script>" not in html and "<b>" not in html
    assert "<mark>&lt;b&gt;fever&lt;/b&gt;</mark>" in html


def test_overlapping_quotes_are_merged_and_missing_ones_ignored():
    assert find_spans("acute appendicitis", ["acute app", "appendicitis", "knee replacement"]) == [(0, 18)]


def test_only_marked_lines_keep_their_real_numbers():
    html = highlight_html("first\nacute fever\nlast", ["fever"], only_marked=True)
    assert ">2</span>" in html and "first" not in html and "last" not in html


def test_stored_time_is_shown_in_pakistan_time():
    assert pakistan_time("2026-12-13T19:31:06+00:00") == "14 Dec 2026, 00:31:06"
