"""Shared sidebar selection state for the dashboard."""

from __future__ import annotations

from dataclasses import dataclass

import streamlit as st

from .config import (
    DEFAULT_FIELD_ID,
    DEFAULT_GROWING_YEAR,
    EXPECTED_FIELDS,
    FARM_DISPLAY_NAME,
    GROWING_YEARS,
)

SELECTION_STATE_KEY = "dashboard_selection"


@dataclass(frozen=True)
class DashboardSelection:
    """The single active farm, field, and growing-season year.

    All seven dashboard views read this object from ``st.session_state`` so
    navigation and sidebar controls stay in sync.
    """

    farm_name: str
    field_id: str
    year: int


def render_sidebar_controls(
    field_options: list[str],
    field_labels: dict[str, str],
) -> DashboardSelection:
    """Render farm, field, and year controls and persist shared selection."""

    ordered = list(
        dict.fromkeys(
            field_id for field_id in EXPECTED_FIELDS if field_id in field_options
        )
    )
    for field_id in field_options:
        if field_id not in ordered:
            ordered.append(field_id)
    option_list = [field_id for field_id in ordered if field_id in field_labels]
    if not option_list:
        option_list = list(EXPECTED_FIELDS)
    if DEFAULT_FIELD_ID not in option_list:
        option_list = [DEFAULT_FIELD_ID, *option_list]

    st.sidebar.title("Row Crop Intelligence")
    st.sidebar.caption("ELVTR capstone dashboard · Iowa Demo Farm")
    st.sidebar.header("Dashboard controls")
    st.sidebar.caption(
        "One shared selection drives all seven dashboard views."
    )

    if st.session_state.get("sidebar_farm") not in (FARM_DISPLAY_NAME,):
        st.session_state["sidebar_farm"] = FARM_DISPLAY_NAME
    farm_name = st.sidebar.selectbox(
        "Farm",
        options=[FARM_DISPLAY_NAME],
        key="sidebar_farm",
        help="Dashboard scope is the Iowa Demo Farm in Kossuth County, Iowa.",
    )

    if st.session_state.get("sidebar_field") not in option_list:
        st.session_state["sidebar_field"] = DEFAULT_FIELD_ID
    field_id = st.sidebar.selectbox(
        "Field",
        options=option_list,
        key="sidebar_field",
        format_func=lambda value: field_labels.get(value, value),
    )

    year_options = list(GROWING_YEARS)
    if st.session_state.get("sidebar_year") not in year_options:
        st.session_state["sidebar_year"] = DEFAULT_GROWING_YEAR
    year = st.sidebar.selectbox(
        "Growing-season year",
        options=year_options,
        key="sidebar_year",
        help="Growing season: April 1–October 31 (214 days).",
    )

    selection = DashboardSelection(
        farm_name=farm_name,
        field_id=field_id,
        year=int(year),
    )
    st.session_state[SELECTION_STATE_KEY] = selection

    st.sidebar.divider()
    st.sidebar.markdown("**Sidebar selection**")
    st.sidebar.caption(
        f"{farm_name} · `{field_id}` · {year} growing season"
    )
    st.sidebar.caption(
        "Use the Field selector to highlight a field on the interactive map."
    )
    return selection


def get_active_selection() -> DashboardSelection | None:
    """Read the shared selection for later dashboard sections."""

    selection = st.session_state.get(SELECTION_STATE_KEY)
    return selection if isinstance(selection, DashboardSelection) else None
