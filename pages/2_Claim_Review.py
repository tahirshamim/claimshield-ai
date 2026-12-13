import streamlit as st

from claimshield.extract import iter_facts
from claimshield.policy import doc_label
from claimshield.ui import page_header, plain

page_header("Claim Review")
claim = st.session_state.get("claim")
if claim is None:
    st.info("No claim has been checked yet.")
    if st.button("Start a new claim", type="primary"):
        st.switch_page("pages/1_New_Claim.py")
    st.stop()

for error in claim.errors:
    st.error(error, icon=":material/cloud_off:")
for warning in claim.warnings:
    st.warning(warning)

result = claim.policy
(st.success if result.ready else st.error)(f"**{result.summary}**")
stay = claim.facts.length_of_stay
amount = claim.facts.billed_amount
category = result.category_label or ("Not covered" if result.complete else "Unknown")
st.markdown(f"**Category:** {plain(category)}")
columns = st.columns(3)
columns[0].metric("Stay", "Unknown" if stay is None else f"{stay} days")
columns[1].metric("Billed (PKR)", "Unknown" if amount is None else f"{amount:,.0f}")
columns[2].metric("Checks failed", len(result.failed))

checklist, details, documents = st.tabs(["Policy checklist", "Extracted details", "Documents"])

with checklist:
    st.caption("These checks are fixed rules from the panel policy. AI does not decide them.")
    order = {"high": 0, "medium": 1, "low": 2}
    failed = sorted(result.failed, key=lambda f: order[f.severity])
    for finding in failed:
        icon = "⚠️" if finding.severity == "low" else "❌"
        with st.container(border=True):
            st.markdown(f"{icon} **{finding.rule_id}** · {plain(finding.message)}")
            notes = [f"{finding.severity.capitalize()} severity"]
            notes += [f"Evidence: “{plain(e.quote)}”" for e in finding.evidence]
            st.caption("  \n".join(notes))
    for finding in (f for f in result.findings if f.passed):
        st.markdown(f"{'✅' if finding.checked else '➖'} **{finding.rule_id}** · {plain(finding.message)}")
    st.caption("➖ means the check could not run because information is missing.")

with details:
    st.caption("AI suggestion. Only facts whose quote was found in a document are used in the checks.")
    rows = []
    for name, fact in iter_facts(claim.extraction):
        evidence = fact.evidence
        source = claim.documents.get(evidence.doc_id) if evidence else None
        rows.append({
            "Field": name.replace("_", " ").replace("pkr", "(PKR)").capitalize(),
            "Value": fact.value or "Not found",
            "Verified": "" if not fact.value else "✅" if evidence and evidence.verified else "⚠️ No",
            "Evidence": evidence.quote if evidence else "",
            "Document": source.filename if source else "",
        })
    st.dataframe(rows, hide_index=True, width="stretch")

with documents:
    doc_id = st.selectbox(
        "Document", list(claim.documents), format_func=lambda d: claim.documents[d].filename
    )
    document = claim.documents[doc_id]
    methods = {
        "none": "text file or PDF text", "gemini_vision": "AI reading of a scan",
        "tesseract": "backup OCR", "mixed": "more than one method", "failed": "could not be read",
    }
    types = ", ".join(sorted(doc_label(t.value) for t in claim.doc_types[doc_id]))
    st.caption(f"Detected as: {types}. Read with: {methods[document.ocr_method]}.")
    masked = st.toggle("Hide personal data", value=True, help="AI only receives the hidden version.")
    st.code(
        claim.masked_texts[doc_id] if masked else document.text,
        language=None, line_numbers=True, wrap_lines=True,
    )
