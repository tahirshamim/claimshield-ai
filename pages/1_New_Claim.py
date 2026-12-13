from datetime import date

import streamlit as st

from claimshield.ingest import SUPPORTED_TYPES, IngestError
from claimshield.pipeline import ClaimForm
from claimshield.samples import list_samples
from claimshield.ui import page_header
from claimshield.workflow import check_new_claim

UPLOAD = "Upload my own files"
DETECT, PLANNED, EMERGENCY = "Detect from documents", "Planned", "Emergency"
PANELS = ["Sehat Card", "Corporate Panel"]

page_header("New Claim")
st.write("Add the claim documents and check them against the panel policy before you submit.")
st.caption(
    "This is a shared demo: checked claims are saved and other visitors can open them. "
    "Never upload a real patient's documents."
)

samples = list_samples()
choice = st.selectbox("Start with", [UPLOAD, *samples], key="sample")
sample = samples.get(choice)
preset = sample.form if sample else {}

# The choice is part of each widget key, so picking another sample loads its own values.
with st.form(f"claim_{choice}"):
    uploads = []
    if sample:
        st.caption("Documents: " + ", ".join(p.name for p in sample.paths))
    else:
        uploads = st.file_uploader(
            "Claim documents (PDF, photo, scan or text)",
            type=sorted(t.lstrip(".") for t in SUPPORTED_TYPES), accept_multiple_files=True,
        )
    left, right = st.columns(2)
    panel = left.selectbox(
        "Panel", PANELS, index=PANELS.index(preset.get("panel", PANELS[0])), key=f"panel_{choice}"
    )
    submitted_on = right.date_input(
        "Submission date", date.fromisoformat(preset["submission_date"]) if preset else date.today(),
        key=f"date_{choice}",
    )
    admission_type = left.selectbox(
        "Admission type", [DETECT, PLANNED, EMERGENCY],
        index=0 if not preset else 2 if preset["emergency"] else 1, key=f"type_{choice}",
    )
    amount = right.number_input(
        "Billed amount (PKR)", min_value=0, step=1000, value=preset.get("billed_amount"),
        placeholder="Read from the bill", key=f"amount_{choice}",
    )
    with st.expander("More details (optional)"):
        pre_approval = st.text_input("Pre-approval number", key=f"approval_{choice}")
        icd_code = st.text_input("ICD-10 code", placeholder="e.g. K35.80", key=f"icd_{choice}")
        patient_ref = st.text_input(
            "Patient reference (not the name)", preset.get("patient_ref", ""), key=f"ref_{choice}",
            help="Used to add up this patient's approved claims for the annual limit.",
        )
        sessions = st.number_input("Dialysis sessions", 1, 31, 1, key=f"sessions_{choice}")
    submitted = st.form_submit_button("Run checks", type="primary")

if submitted:
    files = sample.files() if sample else [(f.name, f.getvalue()) for f in uploads]
    if not files:
        st.error("Add at least one document first.")
        st.stop()
    form = ClaimForm(
        submission_date=submitted_on, panel=panel, patient_ref=patient_ref,
        emergency={DETECT: None, PLANNED: False, EMERGENCY: True}[admission_type],
        billed_amount=amount, pre_approval_number=pre_approval, icd_code=icd_code,
        sessions=int(sessions),
    )
    with st.status("Checking the claim", expanded=True) as status:
        try:
            st.session_state["claim_id"] = check_new_claim(files, form, on_step=st.write)
        except IngestError as error:
            status.update(label="The documents could not be read", state="error")
            st.error(str(error))
            st.stop()
        status.update(label="Checks finished", state="complete")
    st.switch_page("pages/2_Claim_Review.py")
