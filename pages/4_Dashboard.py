import altair as alt
import streamlit as st

from claimshield.dashboard import kpis, load_claims, rejections_by_reason
from claimshield.ui import page_header

BAR_COLOR, TEXT_COLOR, MUTED_COLOR = "#0F766E", "#12303A", "#5B7078"

page_header("Dashboard", "Claims, rejection reasons and money at risk.")
claims = load_claims()
if claims.empty:
    st.info("No claims have been checked yet.")
    st.stop()

# Nothing selected in a filter means everything is shown.
options = {field: sorted(claims[field].unique()) for field in ("status", "risk_level", "source")}
for column, (field, values) in zip(st.columns(3), options.items()):
    label = {"status": "Status", "risk_level": "Risk", "source": "Data"}[field]
    chosen = column.multiselect(label, values, placeholder="All", format_func=str.capitalize)
    if chosen:
        claims = claims[claims[field].isin(chosen)]
if claims.empty:
    st.info("No claims match these filters.")
    st.stop()

numbers = kpis(claims)
ready = numbers["ready_percent"]
tiles = st.columns(4)
tiles[0].metric("Claims", numbers["claims"], border=True)
tiles[1].metric(
    "Ready to submit", "No data" if ready is None else f"{ready:.0f}%", border=True,
    help="Share of the claims checked in ClaimShield that passed all required checks.",
)
tiles[2].metric("High risk", numbers["high_risk"], border=True, help="Unpaid claims with a High risk.")
tiles[3].metric(
    "Money at risk (PKR)", f"{numbers['money_at_risk']:,.0f}", border=True,
    help="Billed amount of rejected claims, and of unpaid claims with a Medium or High risk.",
)

reasons = rejections_by_reason(claims)
st.subheader("Why the panel rejected claims")
if reasons.empty:
    st.write("There are no rejected claims in this selection.")
else:
    base = alt.Chart(reasons).encode(
        x=alt.X("claims:Q", axis=None, scale=alt.Scale(domainMin=0)),
        y=alt.Y(
            "reason:N", sort=None, title=None,
            axis=alt.Axis(labelLimit=340, labelColor=TEXT_COLOR, labelFontSize=13, ticks=False,
                          domain=False, labelPadding=8),
        ),
        tooltip=[
            alt.Tooltip("reason", title="Reason"), alt.Tooltip("claims", title="Rejected claims"),
            alt.Tooltip("amount", title="Billed (PKR)", format=",.0f"),
        ],
    )
    bars = base.mark_bar(color=BAR_COLOR, size=18, cornerRadiusEnd=4)
    counts = base.mark_text(align="left", dx=6, color=TEXT_COLOR, fontSize=13).encode(text="claims:Q")
    st.altair_chart(
        (bars + counts).properties(height=alt.Step(34)).configure_view(strokeWidth=0),
        width="stretch",
    )
    st.caption("Number of rejected claims for each reason. Point at a bar to see the amount.")

st.subheader("Claims")
table = claims.assign(
    status=claims["status"].str.capitalize(),
    reason=claims["rejection_reason"].fillna(claims["top_reason"]).fillna(""),
)
event = st.dataframe(
    table, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row",
    column_order=["claim_no", "category", "billed_amount", "status", "risk_level", "reason",
                  "submission_date", "source"],
    column_config={
        "claim_no": "Claim No", "category": "Category",
        "billed_amount": st.column_config.NumberColumn("Billed (PKR)", format="localized"),
        "status": "Status", "risk_level": "Risk", "reason": "Main reason",
        "submission_date": "Submission date", "source": "Data",
    },
)
rows = event.selection.rows
selected = table.iloc[rows[0]] if rows and rows[0] < len(table) else None
openable = selected is not None and selected["source"] != "Synthetic history"
if st.button("Open claim", type="primary", icon=":material/open_in_new:", disabled=not openable, key="open"):
    st.session_state["claim_id"] = int(selected["id"])
    st.switch_page("pages/2_Claim_Review.py")
if selected is not None and not openable:
    st.caption("History rows have no documents to open.")
elif selected is None:
    st.caption("Tick a row to open the claim. History rows are synthetic and have no documents.")
