#!/usr/bin/env python3
"""Streamlit entrypoint for the Row Crop Intelligence Data Dashboard."""

from __future__ import annotations

import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import streamlit as st  # noqa: E402

from src.config import ConfigurationError, load_config  # noqa: E402
from src.ui import render_dashboard  # noqa: E402


def main() -> None:
    st.set_page_config(
        page_title="Row Crop Intelligence Data Dashboard",
        page_icon="🌱",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    try:
        config = load_config()
    except ConfigurationError as exc:
        st.error(str(exc))
        st.code(
            "export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime",
            language="bash",
        )
        st.stop()

    render_dashboard(config)


if __name__ == "__main__":
    main()
