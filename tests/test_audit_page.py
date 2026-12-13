import json

import pytest

from claimshield import audit, seed
from claimshield.dashboard import load_audit_log
from test_dashboard import open_page


@pytest.mark.parametrize("output", ['{"error": "Timeout"}', "not json", None, "[1]"])
def test_audit_page_shows_any_output(output):
    audit.log_event("extract", provider="gemini", model="m", output_json=output)
    app = open_page("5_Audit_Log.py")
    assert not app.exception
    app.selectbox[0].select("AI calls").run()
    assert not app.exception


def test_demo_audit_log_holds_no_names():
    seed.ensure_seeded()
    text = json.dumps(load_audit_log().to_dict("records"), default=str)
    for secret in ("Ahmed", "Khan", "Sara", "Malik", "Tariq", "Shah", "0000000"):
        assert secret not in text
