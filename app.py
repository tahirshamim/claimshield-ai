"""ClaimShield entry point: page setup, navigation and home page."""

import streamlit as st

from claimshield.seed import ensure_seeded
from claimshield.ui import page_header

st.set_page_config(page_title="ClaimShield", page_icon="🛡️", layout="wide")
st.session_state["app_started"] = True  # see claimshield.ui.page_header
ensure_seeded()


def home() -> None:
    page_header("ClaimShield")
    st.subheader("Check a hospital insurance claim before you submit it")
    st.write(
        "ClaimShield checks Sehat Card and corporate panel claims against the panel policy, "
        "suggests ICD-10 codes with evidence, scores the risk of rejection, and drafts appeals "
        "for rejected claims."
    )
    st.write("Staff review and approve every claim. AI output is only a suggestion.")


page = st.navigation(
    [
        st.Page(home, title="Home", icon=":material/home:", default=True),
        st.Page("pages/1_New_Claim.py", title="New Claim", icon=":material/upload_file:"),
        st.Page("pages/2_Claim_Review.py", title="Claim Review", icon=":material/fact_check:"),
        st.Page("pages/3_Appeals.py", title="Appeals", icon=":material/gavel:"),
        st.Page("pages/4_Dashboard.py", title="Dashboard", icon=":material/bar_chart:"),
        st.Page("pages/5_Audit_Log.py", title="Audit Log", icon=":material/history:"),
    ]
)

page.run()
