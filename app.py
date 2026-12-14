"""ClaimShield entry point: page setup, navigation and home page."""

import streamlit as st

from claimshield.config import ROOT
from claimshield.dashboard import kpis, load_claims
from claimshield.seed import ensure_seeded
from claimshield.ui import page_header

ICON, LOGO = str(ROOT / "assets" / "icon.svg"), str(ROOT / "assets" / "logo.svg")

st.set_page_config(page_title="ClaimShield", page_icon=ICON, layout="wide")
st.logo(LOGO, size="large", icon_image=ICON)
st.session_state["app_started"] = True  # see claimshield.ui.page_header
ensure_seeded()

STEPS = (
    ("upload_file", "Read", "PDFs, scans and phone photos of the claim file."),
    ("fact_check", "Check", "Missing documents, policy limits and the ICD-10 code."),
    ("how_to_reg", "Approve", "AI only suggests. A staff member approves every claim."),
    ("gavel", "Appeal", "Letters for rejected claims that cite the file."),
)


def home() -> None:
    page_header("ClaimShield")
    with st.container(key="hero"):
        st.header("Check a hospital claim before you submit it", anchor=False)
        st.write(
            "Find what would get a Sehat Card or corporate panel claim rejected, fix it, "
            "and appeal when a claim is rejected."
        )
        with st.container(horizontal=True):
            if st.button("Check a claim", type="primary", icon=":material/upload_file:"):
                st.switch_page("pages/1_New_Claim.py")
            if st.button("Open the dashboard", icon=":material/bar_chart:"):
                st.switch_page("pages/4_Dashboard.py")

    st.subheader("How it works", anchor=False)
    for column, (icon, title, text) in zip(st.columns(len(STEPS)), STEPS):
        with column.container(border=True, height="stretch"):
            st.markdown(f"### :primary[:material/{icon}:]")
            st.markdown(f"**{title}**")
            st.caption(text)

    numbers = kpis(load_claims())
    st.subheader("Claims now", anchor=False)
    tiles = st.columns(3)
    tiles[0].metric("Claims", numbers["claims"], border=True)
    tiles[1].metric("High risk", numbers["high_risk"], border=True)
    tiles[2].metric("Money at risk (PKR)", f"{numbers['money_at_risk']:,.0f}", border=True)
    st.caption("Demo claims and synthetic history.")


page = st.navigation(
    {
        "": [st.Page(home, title="Home", icon=":material/home:", default=True)],
        "Claims": [
            st.Page("pages/1_New_Claim.py", title="New Claim", icon=":material/upload_file:"),
            st.Page("pages/2_Claim_Review.py", title="Claim Review", icon=":material/fact_check:"),
            st.Page("pages/3_Appeals.py", title="Appeals", icon=":material/gavel:"),
        ],
        "Insights": [
            st.Page("pages/4_Dashboard.py", title="Dashboard", icon=":material/bar_chart:"),
            st.Page("pages/5_Audit_Log.py", title="Audit Log", icon=":material/history:"),
        ],
    }
)

page.run()
