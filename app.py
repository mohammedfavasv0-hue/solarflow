"""The main screen: the left menu and which page to show."""

import streamlit as st

import amc_page
import database
import enquiry
import projects
import quotation
import service_page
import settings_page
import theme
import ui

st.set_page_config(page_title="SolarFlow", page_icon=ui.sun(64), layout="wide",
                   initial_sidebar_state=240)
database.init_db()
theme.apply()
ui.style()

choice = ui.left_panel()

if choice == "Enquiry":
    enquiry.show()
elif choice == "Quotation":
    quotation.show()
elif choice == "Projects":
    projects.show()
elif choice == "AMC":
    amc_page.show()
elif choice == "Settings":
    settings_page.show()
elif choice == "Service":
    service_page.show()
