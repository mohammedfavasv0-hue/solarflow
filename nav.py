"""The Settings tab names, and the little links that jump to them."""

import streamlit as st

STAFF = "👷 Staff"
CONTACTS = "🤝 Contacts"
LISTS = "📋 Lists"
RULES = "📏 Rules"
COMPANY = "🏢 Company"
MATERIALS = "📦 Materials"
FIXES = "🧹 Data fixes"
IMPORT = "📥 Data import"
TABS = [STAFF, CONTACTS, LISTS, RULES, COMPANY, MATERIALS, FIXES, IMPORT]


def go_to_settings(tab):
    # runs before the page is redrawn, so the left menu can still be changed
    st.session_state["menu"] = "Settings"
    st.session_state["settings_tab"] = tab


def settings_links(page, *tabs):
    """A short note with a button for each Settings tab this page depends on."""
    st.caption("Edit the lists and rules used here in **Settings** (save your typing first):")
    with st.container(horizontal=True):
        for tab in tabs:
            st.button(f"⚙️ {tab.split(' ', 1)[1]}", key=f"link_{page}_{tab}",
                      on_click=go_to_settings, args=(tab,))
