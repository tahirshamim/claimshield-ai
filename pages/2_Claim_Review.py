import streamlit as st

from claimshield import icd
from claimshield.extract import iter_facts
from claimshield.messages import patient_message, whatsapp_link
from claimshield.policy import doc_label, load_policy
from claimshield.risk import past_rejections
from claimshield.ui import highlight_html, page_header, pakistan_time, plain
from claimshield.workflow import (
    WorkflowError, approve_and_submit, confirm_code, get_row, load_claim, mark_paid, mark_rejected,
)

RISK_COLORS = {"Low": "green", "Medium": "orange", "High": "red"}


def field_label(name: str) -> str:
    return name.replace("_", " ").replace("pkr", "(PKR)").capitalize()


page_header("Claim Review")
claim_id = st.session_state.get("claim_id")
claim = load_claim(claim_id) if claim_id else None
if claim is None:
    st.info("No claim is open.")
    if st.button("Start a new claim", type="primary"):
        st.switch_page("pages/1_New_Claim.py")
    st.stop()

row = get_row(claim_id)
st.markdown(f"**Claim {row['claim_no']}** · {row['status'].capitalize()}")
for error in claim.errors:
    st.error(error, icon=":material/cloud_off:")
for warning in claim.warnings:
    st.warning(warning)

# Result and risk
result, risk = claim.policy, claim.risk
(st.success if result.ready else st.error)(f"**{result.summary}**")
category = result.category_label or ("Not covered" if result.complete else "Unknown")
with st.container(border=True):
    left, right = st.columns([1, 3], vertical_alignment="center")
    left.caption("Rejection risk")
    if result.complete:
        left.badge(f"{risk.level} risk", color=RISK_COLORS[risk.level])
        right.markdown(f"**Main reason:** {plain(risk.top_reason)}")
        rejected, total, common = past_rejections(result.category)
        if rejected:
            right.caption(
                f"Past claims (demo data): {rejected} of {total} {plain(category)} claims were "
                f"rejected, most often for: {plain(common).lower()}."
            )
    else:
        left.badge("Unknown", color="gray")
        right.markdown("The risk cannot be scored until the claim details are read.")

st.markdown(f"**Category:** {plain(category)}")
stay, amount = claim.facts.length_of_stay, claim.facts.billed_amount
columns = st.columns(3)
columns[0].metric("Stay", "Unknown" if stay is None else f"{stay} days")
columns[1].metric("Billed (PKR)", "Unknown" if amount is None else f"{amount:,.0f}")
columns[2].metric("Checks failed", len(result.failed))

# ICD-10 code
with st.container(border=True):
    st.subheader("ICD-10 code")
    current = claim.facts.icd_codes[0] if claim.facts.icd_codes else None
    suggestion = claim.icd
    if current:
        state = "Confirmed by staff" if claim.icd_confirmed else (
            "AI suggestion" if suggestion and current == suggestion.code else "Written in the claim"
        )
        st.markdown(f"**{current}** · {plain(icd.lookup(current))}")
        st.caption(state)
    else:
        st.write("No code is set yet. Please confirm one below." if suggestion else "No code was found.")
    if suggestion:
        if current != suggestion.code:
            st.info(f"AI suggests **{suggestion.code}** · {plain(suggestion.description)}")
        st.progress(suggestion.confidence, f"AI confidence {suggestion.confidence:.0%}")
        st.caption(f"Why: {plain(suggestion.rationale)}")
        source = claim.documents.get(suggestion.evidence.doc_id)
        if source:
            st.caption(f"Evidence from {plain(source.filename)}")
            st.html(highlight_html(
                claim.masked_texts[suggestion.evidence.doc_id], [suggestion.evidence.quote],
                only_marked=True,
            ))
        else:
            st.caption("The evidence quote was not found in the documents. Please check the code.")

    editable = row["status"] == "checked"
    options = dict.fromkeys(claim.facts.icd_codes)
    if suggestion:
        options |= dict.fromkeys([suggestion.code, *(c for c, _ in suggestion.alternatives)])
    with st.form("icd_form", border=False):
        picked = st.selectbox(
            "Choose the code", list(options), format_func=lambda c: f"{c} · {icd.lookup(c)}",
            index=0 if options else None, placeholder="No suggestions", disabled=not editable,
        )
        typed = st.text_input("Or type another code", placeholder="e.g. K35.80", disabled=not editable)
        if st.form_submit_button("Confirm code", disabled=not editable) and (typed.strip() or picked):
            try:
                confirm_code(claim_id, typed.strip() or picked)
                st.rerun()
            except ValueError as error:
                st.error(str(error))

# Staff approval and what happened next
reasons = load_policy()["rejection_reasons"]


def step(action, *args) -> None:
    """Run a status change from a button and show why it was refused, if it was."""
    try:
        action(*args)
    except WorkflowError as error:
        st.session_state["step_error"] = str(error)


with st.container(border=True):
    st.subheader("Staff approval")
    if problem := st.session_state.pop("step_error", None):
        st.error(problem)
    if row["status"] == "checked":
        st.write("AI only suggests. A staff member must review the claim before it is submitted.")
        name = st.text_input("Your name", key=f"approver_{claim_id}", help="Saved in the audit log.")
        reviewed = st.checkbox("I have reviewed the AI findings", key=f"reviewed_{claim_id}")
        accept = result.ready or st.checkbox(
            "Some checks failed. I still want to submit this claim", key=f"accept_{claim_id}"
        )
        st.button(
            "Approve and submit", type="primary", key="approve",
            disabled=not (name.strip() and reviewed and accept),
            on_click=step, args=(approve_and_submit, claim_id, name, reviewed, accept),
        )
        if not (name.strip() and reviewed and accept):
            st.caption("Enter your name, press Enter, and tick every box to unlock the button.")
    else:
        st.markdown(
            f"Approved and submitted by **{plain(row['approved_by'])}** on "
            f"{pakistan_time(row['approved_at'])}"
        )
    if row["status"] == "submitted":
        st.write("What did the panel decide? ClaimShield does not contact the insurer.")
        st.button("Mark as paid", key="paid", on_click=step, args=(mark_paid, claim_id))
        reason = st.selectbox(
            "Rejection reason", list(reasons), index=None, key=f"reason_{claim_id}",
            format_func=lambda key: reasons[key]["label"], placeholder="Choose a reason",
        )
        note = st.text_input("Panel's words (optional)", key=f"note_{claim_id}")
        st.button(
            "Mark as rejected", key="rejected", disabled=reason is None,
            on_click=step, args=(mark_rejected, claim_id, reason, note),
        )
    elif row["status"] in ("rejected", "appealed"):
        st.error(f"**Rejected by the panel:** {plain(reasons[row['rejection_reason']]['label'])}")
        if row["rejection_note"]:
            st.caption(f"Panel's words: {plain(row['rejection_note'])}")
        label = "Write an appeal" if row["status"] == "rejected" else "Open the appeal"
        if st.button(label, type="primary", key="appeal"):
            st.switch_page("pages/3_Appeals.py")

with st.container(border=True, key="patient_update"):
    st.subheader("Patient update")
    messages = patient_message(row["status"], row["claim_no"], result)
    language = st.segmented_control(
        "Language", list(messages), default="English", required=True, key="language"
    )
    # "plaintext" makes the browser lay out Urdu from right to left.
    st.html("<style>.st-key-patient_update pre, .st-key-patient_update pre * {display: block;"
            " unicode-bidi: plaintext; text-align: start; font-family: 'Source Sans', 'Segoe UI',"
            " Tahoma, sans-serif !important; font-size: 1.05rem; line-height: 1.9}</style>")
    st.code(messages[language], language=None, wrap_lines=True)
    st.link_button("Open in WhatsApp", whatsapp_link(messages[language]), icon=":material/chat:")
    st.caption("Copy the text with the icon in its corner. Nothing is sent automatically.")

checklist, details, documents = st.tabs(["Policy checklist", "Extracted details", "Documents"])

with checklist:
    st.caption("These checks are fixed rules from the panel policy. AI does not decide them.")
    order = {"high": 0, "medium": 1, "low": 2}
    for finding in sorted(result.failed, key=lambda f: order[f.severity]):
        icon = "⚠️" if finding.severity == "low" else "❌"
        with st.container(border=True):
            st.markdown(f"{icon} **{finding.rule_id}** · {plain(finding.message)}")
            notes = [f"{finding.severity.capitalize()} severity"]
            notes += [f"Evidence: “{plain(e.quote)}”" for e in finding.evidence]
            st.caption("  \n".join(notes))
    for finding in (f for f in result.findings if f.passed):
        st.markdown(f"{'✅' if finding.checked else '➖'} **{finding.rule_id}** · {plain(finding.message)}")
    st.caption("➖ means the check could not run because information is missing.")

facts = [(name, fact) for name, fact in iter_facts(claim.extraction)]

with details:
    st.caption(
        "AI suggestion. Dates, amounts, age and approval numbers are used in the checks only if "
        "their quote was found in a document."
    )
    rows = []
    for name, fact in facts:
        evidence = fact.evidence
        source = claim.documents.get(evidence.doc_id) if evidence else None
        rows.append({
            "Field": field_label(name),
            "Value": fact.value or "Not found",
            "Verified": "" if not fact.value else "✅" if evidence and evidence.verified else "⚠️ No",
            "Evidence": evidence.quote if evidence else "",
            "Document": source.filename if source else "",
        })
    st.dataframe(rows, hide_index=True, width="stretch")

with documents:
    main_doc = claim.icd.evidence.doc_id if claim.icd else None
    ids = list(claim.documents)
    doc_id = st.selectbox(
        "Document", ids, index=ids.index(main_doc) if main_doc in ids else 0,
        format_func=lambda d: claim.documents[d].filename,
    )
    document = claim.documents[doc_id]
    methods = {
        "none": "text file or PDF text", "gemini_vision": "AI reading of a scan",
        "tesseract": "backup OCR", "mixed": "more than one method", "failed": "could not be read",
    }
    types = ", ".join(sorted(doc_label(t.value) for t in claim.doc_types[doc_id]))
    st.caption(f"Detected as: {types}. Read with: {methods[document.ocr_method]}.")

    quotes: dict[str, list[str]] = {}
    for name, fact in facts:
        if fact.evidence and fact.evidence.verified and fact.evidence.doc_id == doc_id:
            quotes.setdefault(field_label(name), []).append(fact.evidence.quote)
    everything, nothing = "All evidence", "Nothing"
    shown = st.selectbox("Highlight", [everything, *quotes, nothing])
    marked = [q for group in quotes.values() for q in group] if shown == everything else quotes.get(shown, [])
    hide = st.toggle("Hide personal data", value=True, help="AI only receives the hidden version.")
    if hide:
        st.html(highlight_html(claim.masked_texts[doc_id], marked))
    else:
        st.html(highlight_html(document.text, [claim.masker.unmask(q) for q in marked]))
