"""Light or night: remembers the choice and gives Streamlit the matching colours."""

import streamlit as st
from streamlit import config

import colors
import database

CHOICES = {
    "light": ":material/light_mode: Light",
    "night": ":material/dark_mode: Night",
}


def palette():
    """The colours that are switched on now."""
    return colors.palette(st.session_state.get("theme_mode", "light"))


def apply():
    """Call at the top of every run, before anything is drawn."""
    mode = database.get_theme()
    st.session_state["theme_mode"] = mode
    st.session_state["theme_switch"] = mode
    options = colors.theme_options(mode)
    if (st.session_state.get("theme_sent") != mode
            or config.get_option("theme.backgroundColor") != options["theme.backgroundColor"]):
        # Streamlit has no public command for changing its theme while running,
        # so its settings are changed directly and the page is drawn once more.
        for key, value in options.items():
            config.set_option(key, value)
        st.session_state["theme_sent"] = mode
        st.rerun()


def switch_box():
    """The Light / Night switch in the left panel."""
    st.segmented_control(
        "Theme", list(CHOICES), format_func=CHOICES.get, key="theme_switch", required=True,
        label_visibility="collapsed", width="stretch",
        on_change=lambda: database.save_theme(st.session_state["theme_switch"]))
