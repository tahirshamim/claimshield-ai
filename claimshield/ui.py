"""Small UI helpers shared by every Streamlit page."""

import re

import streamlit as st

SAFETY_BANNER = "Synthetic/anonymized data only, not medical advice"


def page_header(title: str) -> None:
    """Draw the safety banner and title.

    Pages call this themselves because Streamlit can run a page file without app.py
    when a page URL is the first request after a server start.
    """
    st.warning(SAFETY_BANNER, icon=":material/warning:")
    st.title(title)


def plain(text: str | None) -> str:
    """Escape document text so it is shown literally, not as Markdown, math or HTML."""
    return re.sub(r"([\\`*_{}\[\]()#+\-.!|~$<>:])", r"\\\1", " ".join((text or "").split()))
