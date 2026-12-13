import json

import streamlit as st

from claimshield.dashboard import load_audit_log
from claimshield.ui import page_header, pakistan_time

page_header("Audit Log")
st.write(
    "Every AI call and every staff action is recorded here. The log cannot be edited. AI output "
    "is stored with personal data masked."
)
log = load_audit_log()
if log.empty:
    st.info("Nothing has been logged yet.")
    st.stop()

ALL, AI, STAFF = "All events", "AI calls", "Status and staff actions"
left, middle, right = st.columns(3)
kind = left.selectbox("Events", [ALL, AI, STAFF])
claim_no = middle.selectbox("Claim", ["All", *filter(None, log["claim_no"].unique())])
action = right.selectbox("Action", ["All", *sorted(log["action"].unique())])
if kind != ALL:
    log = log[(log["provider"] != "") == (kind == AI)]
if claim_no != "All":
    log = log[log["claim_no"] == claim_no]
if action != "All":
    log = log[log["action"] == action]
if log.empty:
    st.info("No events match these filters.")
    st.stop()


def result(output: str, provider: str) -> str:
    """Short outcome: the error of a failed AI call, otherwise OK."""
    if not provider:
        return ""
    try:
        data = json.loads(output or "{}")
    except ValueError:
        return "OK"
    return f"Failed: {data['error']}" if isinstance(data, dict) and set(data) == {"error"} else "OK"


view = log.assign(
    time=log["ts"].map(pakistan_time),
    result=[result(o, p) for o, p in zip(log["output_json"], log["provider"])],
    fallback_used=log["fallback_used"].astype(bool), cached=log["cached"].astype(bool),
)
event = st.dataframe(
    view, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row",
    column_order=["time", "actor", "claim_no", "action", "result", "model", "latency_ms",
                  "fallback_used", "cached", "input_sha256"],
    column_config={
        "time": "Time (Pakistan)", "actor": "Who", "claim_no": "Claim No", "action": "Action",
        "result": "AI result", "model": "Model",
        "latency_ms": st.column_config.NumberColumn("Time taken (ms)", format="localized"),
        "fallback_used": "Backup AI", "cached": "Saved answer", "input_sha256": "Input fingerprint",
    },
)
rows = event.selection.rows
if rows and rows[0] < len(view):
    output = view.iloc[rows[0]]["output_json"]
    st.subheader("Recorded output")
    st.code(output or "No output was recorded for this event.", language="json", wrap_lines=True)
else:
    st.caption("Tick a row to see the recorded output.")
