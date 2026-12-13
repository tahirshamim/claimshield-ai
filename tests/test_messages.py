from urllib.parse import parse_qs, urlsplit

import pytest

from claimshield.messages import LANGUAGES, patient_message, whatsapp_link
from claimshield.schemas import Finding, PolicyResult


def policy(*failed):
    return PolicyResult(category=None, category_label=None, findings=[
        Finding(rule_id="R", reason_key=r, severity="high", passed=False, message="", items=items)
        for r, items in failed
    ])


def test_missing_items_are_listed_once():
    messages = patient_message("checked", "CS-1", policy(
        ("missing_document", ["Chest X-ray report"]),
        ("referenced_not_attached", ["Chest X-ray report"]), ("stay_over_limit", ["Stay 9 days"]),
    ))
    for text in messages.values():
        assert text.count("Chest X-ray report") == 1 and "Stay" not in text


def test_checked_claim_without_missing_items():
    assert "being checked" in patient_message("checked", "CS-1", policy())["English"]


@pytest.mark.parametrize("status", ["submitted", "rejected", "appealed", "paid"])
def test_every_status_has_three_languages(status):
    messages = patient_message(status, "CS-1", policy(("missing_document", ["X"])))
    assert tuple(messages) == LANGUAGES
    assert all("CS-1" in text and "{" not in text for text in messages.values())


def test_whatsapp_link_keeps_the_text():
    text = patient_message("paid", "CS-1", policy())["Urdu"]
    assert parse_qs(urlsplit(whatsapp_link(text)).query)["text"] == [text]
