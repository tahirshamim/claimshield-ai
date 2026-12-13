import pytest
from streamlit.testing.v1 import AppTest

from claimshield import workflow
from claimshield.config import ROOT
from test_workflow import FILES, FORM


@pytest.fixture
def claim_id(fake_llm):
    return workflow.check_new_claim(FILES, FORM)


def open_review(claim_id):
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    app.session_state["claim_id"] = claim_id
    return app.switch_page("pages/2_Claim_Review.py").run()


def test_submit_is_locked_until_name_and_checkbox(claim_id):
    app = open_review(claim_id)
    assert app.button(key="approve").disabled
    app.text_input(key=f"approver_{claim_id}").set_value("Ayesha").run()
    assert app.button(key="approve").disabled
    app.checkbox(key=f"reviewed_{claim_id}").check().run()
    assert not app.button(key="approve").disabled
    app.button(key="approve").click().run()
    assert not app.exception
    assert workflow.get_row(claim_id)["status"] == "submitted"


def test_failed_checks_add_a_checkbox(claim_id):
    workflow.confirm_code(claim_id, "J18.9")
    app = open_review(claim_id)
    app.text_input(key=f"approver_{claim_id}").set_value("Ayesha")
    app.checkbox(key=f"reviewed_{claim_id}").check().run()
    assert app.button(key="approve").disabled
    app.checkbox(key=f"accept_{claim_id}").check().run()
    assert not app.button(key="approve").disabled


def test_rejection_is_recorded_from_the_page(claim_id):
    workflow.approve_and_submit(claim_id, "Ayesha", True)
    app = open_review(claim_id)
    assert app.button(key="rejected").disabled
    app.selectbox(key=f"reason_{claim_id}").select("late_submission").run()
    app.button(key="rejected").click().run()
    assert not app.exception
    assert workflow.get_row(claim_id)["rejection_reason"] == "late_submission"
    assert any("Late submission" in e.value for e in app.error)
