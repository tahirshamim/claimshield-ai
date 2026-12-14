import streamlit as st

from claimshield.appeal import check_citations, to_docx, write_appeal
from claimshield.dashboard import SOURCES, load_claims
from claimshield.policy import load_policy
from claimshield.ui import page_header, plain
from claimshield.workflow import (
    WorkflowError, approve_appeal, get_appeal, get_row, load_claim, save_appeal_draft,
)

page_header("Appeals", "Answer a rejection with evidence from the claim file.")
claims = load_claims()
claims = claims[
    claims["status"].isin(["rejected", "appealed"]) & (claims["source"] != SOURCES["history"])
]
if claims.empty:
    st.info("No claim has been rejected. Submit a claim and mark it as rejected to appeal it here.")
    st.stop()

labels = {
    row.id: f"{row.claim_no} · {row.category} · {row.status.capitalize()}"
    for row in claims.itertuples()
}
ids = list(labels)
current = st.session_state.get("claim_id")
claim_id = st.selectbox(
    "Claim", ids, index=ids.index(current) if current in ids else 0, format_func=labels.get
)
st.session_state["claim_id"] = claim_id
claim, row, appeal = load_claim(claim_id), get_row(claim_id), get_appeal(claim_id)
reason = row["rejection_reason"]
st.error(f"**Rejected by the panel:** {plain(load_policy()['rejection_reasons'][reason]['label'])}")
letter_key = f"letter_{claim_id}"

if row["status"] == "rejected":
    words = st.text_area(
        "What the panel wrote (optional)", row["rejection_note"] or "", key=f"words_{claim_id}",
        height=80,
    )
    if st.button("Write a new draft" if appeal else "Write the appeal letter", key="write",
                 icon=":material/edit_document:",
                 type="secondary" if appeal else "primary"):
        with st.spinner("Finding evidence and writing the letter"):
            result = write_appeal(claim, row["claim_no"], reason, words, claim_id)
        save_appeal_draft(claim_id, result.letter)
        st.session_state[letter_key] = result.letter
        st.session_state[f"notes_{claim_id}"] = (result.error, result.dropped)
        st.rerun()
if appeal is None:
    st.caption("AI suggests arguments. Each quote is checked in the documents before it is used.")
    st.stop()

if row["status"] == "appealed":
    st.success("This appeal was approved. ClaimShield does not send it to the panel.")
    st.text_area("Approved letter", appeal["letter"], height=600, disabled=True, key="approved")
    st.download_button(
        "Download Word file", to_docx(appeal["letter"]), f"appeal_{row['claim_no']}.docx",
        type="primary", icon=":material/download:",
    )
    st.stop()

error, dropped = st.session_state.get(f"notes_{claim_id}", (None, 0))
if error:
    st.warning(f"AI could not help, so this draft uses only the saved claim details. {error}")
if dropped:
    st.warning(f"{dropped} AI argument(s) were removed because their evidence could not be verified.")
st.session_state.setdefault(letter_key, appeal["letter"])
letter = st.text_area(
    "AI draft. Edit it before you approve", key=letter_key, height=600,
    help="Personal data stays masked. Add the patient's details on your own letterhead.",
)
good, problems = check_citations(letter, claim)
if good:
    st.success(f"{good} citation(s) match the documents.")
for problem in problems:
    st.error(plain(problem))
if "[" in letter.replace("[Doc:", ""):
    st.info("Fill in or delete the parts in [square brackets] before you send the letter.")

with st.container(border=True):
    st.subheader("Staff approval")
    if refused := st.session_state.pop("appeal_error", None):
        st.error(refused)
    name = st.text_input("Your name", key=f"appeal_name_{claim_id}", help="Saved in the audit log.")
    reviewed = st.checkbox("I have reviewed this letter and its evidence", key=f"appeal_ok_{claim_id}")

    def approve() -> None:
        try:
            approve_appeal(claim_id, letter, name, reviewed)
        except WorkflowError as problem:
            st.session_state["appeal_error"] = str(problem)

    unlocked = bool(name.strip() and reviewed and letter.strip() and not problems)
    st.button("Approve the appeal", type="primary", icon=":material/how_to_reg:", key="approve_appeal", disabled=not unlocked,
              on_click=approve)
    if not unlocked:
        st.caption("Enter your name, press Enter, and tick the box. Wrong citations must be fixed.")
    st.caption("The Word file is available after approval.")
