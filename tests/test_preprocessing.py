import pytest

from backend.preprocessing import clean_body, clean_title, combine_text, map_labels, remove_boilerplate


def test_cleaning_keeps_technical_terms():
    body = ("### Description\n<!-- hidden -->\n<b>It breaks</b> 🚀 see https://x.io/a\n"
            "```\nValueError: E1234 secretvariable\n```\nIt breaks\n- [x] I searched")
    text = clean_body(body)
    assert "ValueError" in text and "E1234" in text
    for noise in ("hidden", "<b>", "https", "secretvariable", "🚀", "searched", "Description"):
        assert noise not in text


def test_empty_values():
    assert clean_body(None) == "" and combine_text(None, None) == ""


@pytest.mark.parametrize("title", ["BUG: it fails", "[Bug] it fails", "bug report: it fails"])
def test_title_tags_that_leak_the_label_are_removed(title):
    assert clean_title(title) == "it fails"


@pytest.mark.parametrize("labels,expected", [
    (["Type: Bug"], ("Bug Report", "mapped")), (["type:enhancement"], ("Feature Request", "mapped")),
    (["kind/docs"], ("Documentation", "mapped")), (["🐛 Bug"], ("Bug Report", "mapped")),
    (["bug", "performance"], ("Performance", "mapped")), (["bug", "enhancement"], (None, "conflict")),
    (["debugging"], (None, "unmapped")), ([], (None, "unmapped"))])
def test_label_mapping(labels, expected):
    assert map_labels(labels) == expected


def test_boilerplate_removed():
    assert "template line" not in "".join(remove_boilerplate([f"template line\nunique {i}" for i in range(10)]))
