"""Settings from environment variables / .env (local) or st.secrets (Streamlit Cloud)."""

import os
from dataclasses import dataclass, field
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv
from streamlit.errors import StreamlitAPIException

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
POLICY_PATH = DATA_DIR / "policy.yaml"
DB_PATH = ROOT / "claimshield.db"

load_dotenv(ROOT / ".env", encoding="utf-8")


def get_setting(name: str) -> str | None:
    """Return a setting, preferring the environment; blank values count as unset."""
    value = os.environ.get(name, "").strip()
    if value:
        return value
    try:
        return str(st.secrets.get(name, "")).strip() or None
    except (FileNotFoundError, StreamlitAPIException):  # no secrets.toml, normal locally
        return None


@dataclass(frozen=True)
class Settings:
    # repr=False keeps keys out of logs and tracebacks
    gemini_api_key: str | None = field(repr=False)
    groq_api_key: str | None = field(repr=False)
    gemini_model: str | None
    gemini_vision_model: str | None
    groq_model: str | None
    tesseract_cmd: str | None


def get_settings() -> Settings:
    return Settings(
        gemini_api_key=get_setting("GEMINI_API_KEY"),
        groq_api_key=get_setting("GROQ_API_KEY"),
        gemini_model=get_setting("GEMINI_MODEL"),
        gemini_vision_model=get_setting("GEMINI_VISION_MODEL"),
        groq_model=get_setting("GROQ_MODEL"),
        tesseract_cmd=get_setting("TESSERACT_CMD"),
    )
