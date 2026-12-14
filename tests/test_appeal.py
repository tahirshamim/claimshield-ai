import io
import json

import pytest
from docx import Document
from streamlit.testing.v1 import AppTest

from claimshield import appeal, llm, seed, workflow
from claimshield.config import ROOT
from claimshield.workflow import WorkflowError

KNEE = 3  # the rejected demo claim
GOOD = {
    "argument": "Six months of physiotherapy did not help.", "doc_id": "D4",
    "quote": "Painkillers, injections and six months of physiotherapy have failed",
}


@pytest.fixture
def claim():
    seed.ensure_seeded()
    return workflow.load_claim(KNEE)


@pytest.fixture
def answer(monkeypatch):
    prompts = []

    def set_points(*points):
        def call(model, prompt, schema, images):
            prompts.append(prompt)
            return json.dumps({"points": points})
        monkeypatch.setattr(llm, "_call_gemini", call)
        return prompts

    return set_points


def write(claim, words=""):
    return appeal.write_appeal(claim, "CS-1", "no_preapproval", words, KNEE)


def test_letter_cites_the_real_line(claim, answer):
    answer(GOOD)
    result = write(claim)
    assert "[Doc: orthopedic_note.pdf, L13]" in result.letter
    assert "Planned surgery needs a pre-approval number" in result.letter
    assert appeal.check_citations(result.letter, claim) == (1, [])


def test_invented_quotes_and_numbers_are_removed(claim, answer):
    answer(
        GOOD,
        GOOD | {"quote": "The panel gave approval number PA-778 on the phone"},
        GOOD | {"argument": "The patient waited 14 months."},
    )
    result = write(claim)
    assert (len(result.points), result.dropped) == (1, 2)
    assert "PA-778" not in result.letter and "14 months" not in result.letter


def test_wrong_document_id_is_corrected(claim, answer):
    answer(GOOD | {"doc_id": "D1"})
    assert "orthopedic_note.pdf" in write(claim).points[0].citation


def test_ai_outage_still_gives_a_cited_letter(claim, monkeypatch):
    def down(*args, **kwargs):
        raise llm.LLMError("AI down.")

    monkeypatch.setattr(llm, "generate_json", down)
    result = write(claim)
    assert result.error and result.points
    assert appeal.check_citations(result.letter, claim)[1] == []


def test_names_are_not_sent_to_the_ai(claim, answer):
    prompts = answer(GOOD)
    write(claim, "Patient Tariq H. Shah had no approval. Call 0300-0000000.")
    for secret in ("Tariq", "Shah", "0300-0000000"):
        assert secret not in prompts[0]


def test_edited_citations_are_checked_again(claim, answer):
    answer(GOOD)
    letter = write(claim).letter
    assert appeal.check_citations(letter.replace("L13]", "L2]"), claim)[1]
    assert appeal.check_citations(letter.replace("six months", "nine years"), claim)[1]
    assert appeal.check_citations(letter + "\n[Doc: made_up.pdf]", claim)[1]


def test_every_reason_gives_a_letter(claim, answer):
    answer(GOOD)
    for reason in appeal.load_policy()["rejection_reasons"]:
        letter = appeal.write_appeal(claim, "CS-1", reason).letter
        assert "None" not in letter and "{" not in letter


def test_word_file_holds_the_letter():
    text = "\n".join(p.text for p in Document(io.BytesIO(appeal.to_docx("Subject: A\n\nOne\ntwo"))).paragraphs)
    assert text == "Subject: A\nOne\ntwo"


def test_appeal_needs_a_rejected_claim_and_approval(claim):
    with pytest.raises(WorkflowError):
        workflow.save_appeal_draft(1, "x")
    with pytest.raises(WorkflowError):
        workflow.approve_appeal(KNEE, "letter", "", True)
    workflow.approve_appeal(KNEE, "letter", "Ayesha", True)
    assert workflow.get_row(KNEE)["status"] == "appealed"
    assert workflow.get_appeal(KNEE)["status"] == "approved"
    with pytest.raises(WorkflowError):
        workflow.approve_appeal(KNEE, "letter", "Ayesha", True)


def test_appeal_page_from_draft_to_download(answer):
    answer(GOOD)
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    app.switch_page("pages/3_Appeals.py").run()
    app.button(key="write").click().run()
    assert not app.exception
    assert app.button(key="approve_appeal").disabled
    letter = app.text_area(key=f"letter_{KNEE}")
    good = letter.value
    app.text_input(key=f"appeal_name_{KNEE}").set_value("Ayesha")
    app.checkbox(key=f"appeal_ok_{KNEE}").check()
    letter.set_value(good.replace("L13]", "L2]")).run()
    assert app.button(key="approve_appeal").disabled  # a wrong citation blocks approval
    app.text_area(key=f"letter_{KNEE}").set_value(good + "\n\nEdited by staff.").run()
    app.button(key="approve_appeal").click().run()
    assert not app.exception
    assert workflow.get_appeal(KNEE)["letter"].endswith("Edited by staff.")
    assert "approved" in app.success[0].value
