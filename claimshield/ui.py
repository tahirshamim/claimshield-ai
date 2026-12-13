"""Small UI helpers shared by every Streamlit page."""

import html
import re
from datetime import datetime, timedelta, timezone

import streamlit as st
from rapidfuzz import fuzz

SAFETY_BANNER = "Synthetic/anonymized data only, not medical advice"


def page_header(title: str) -> None:
    """Draw the safety banner and title.

    Streamlit can run a page file without app.py when a page URL is the first request
    after a server start. In that case go to app.py once, so the navigation is set up.
    """
    if "app_started" not in st.session_state:
        st.switch_page("app.py")
    st.warning(SAFETY_BANNER, icon=":material/warning:")
    st.title(title)


def pakistan_time(timestamp: str) -> str:
    """A stored UTC time as Pakistan time, which has no daylight saving."""
    local = datetime.fromisoformat(timestamp).astimezone(timezone(timedelta(hours=5)))
    return local.strftime("%d %b %Y, %H:%M:%S")


def plain(text: str | None) -> str:
    """Escape document text so it is shown literally, not as Markdown, math or HTML."""
    return re.sub(r"([\\`*_{}\[\]()#+\-.!|~$<>:])", r"\\\1", " ".join((text or "").split()))


def find_spans(text: str, quotes: list[str]) -> list[tuple[int, int]]:
    """Character ranges of the quotes in the text, merged and in order."""
    spans = []
    for quote in quotes:
        words = quote.split()
        if not words:
            continue
        exact = re.search(r"\s+".join(map(re.escape, words)), text, re.IGNORECASE)
        if exact:
            spans.append(exact.span())
        elif 8 <= len(quote) <= len(text):
            close = fuzz.partial_ratio_alignment(quote, text, score_cutoff=85)
            if close:
                spans.append((close.dest_start, close.dest_end))
    merged: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


def highlight_html(text: str, quotes: list[str], only_marked: bool = False) -> str:
    """Numbered document lines with the quotes marked. All document text is HTML-escaped.

    only_marked=True leaves out lines without a mark but keeps the real line numbers.
    """
    spans = find_spans(text, quotes)
    rows, position = [], 0
    for number, line in enumerate(text.split("\n"), start=1):
        end_of_line, cursor, parts = position + len(line), position, []
        for start, end in spans:
            start, end = max(start, position), min(end, end_of_line)
            if start < end:
                parts.append(html.escape(text[cursor:start]))
                parts.append(f"<mark>{html.escape(text[start:end])}</mark>")
                cursor = end
        parts.append(html.escape(text[cursor:end_of_line]))
        position = end_of_line + 1
        if only_marked and len(parts) == 1:
            continue
        rows.append(
            f'<div style="display:flex"><span style="flex:0 0 2.75rem;color:#6B7F86;'
            f'user-select:none">{number}</span><span style="white-space:pre-wrap;'
            f'overflow-wrap:anywhere;min-width:0">{"".join(parts) or "&nbsp;"}</span></div>'
        )
    return (
        '<div style="font-family:monospace;font-size:0.85rem;line-height:1.6;background:#F1F7F7;'
        'border-radius:8px;padding:1rem;max-height:560px;overflow:auto">'
        f'<style>mark{{background:#FFE28A;color:inherit;border-radius:3px;padding:0 2px}}</style>'
        f'{"".join(rows)}</div>'
    )
