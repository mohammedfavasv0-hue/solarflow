"""The Settings page: staff, contacts, lists, rules, company, materials and data fixes."""

import base64
import io
import json

import pandas as pd
import streamlit as st
from PIL import Image

import amc_data
import import_page
import lists
import nav
import people_pages
import proposal
import quotation_data
import ui
from people import SETTING_NAMES
from people_widgets import staff_box

COMPANY = [
    ("company_name", "Company name"), ("company_address", "Address"),
    ("company_phone", "Phone 1"), ("company_phone2", "Phone 2"), ("company_email", "Email"),
]
BANK = [
    ("bank_account_type", "Bank account type"), ("bank_account_name", "Account holder name"),
    ("bank_name", "Bank and branch"), ("bank_account_no", "Account number"),
    ("bank_ifsc", "IFSC code"),
]
PEOPLE = [
    ("signatory", "Signed by (last page)"), ("signatory_title", "Signer's job title"),
    ("signatory_phone", "Signer's phone"), ("contact_person", "Contact person"),
    ("prepared_by", "Prepared by"), ("prepared_title", "Prepared by: job title"),
    ("approved_by", "Approved by"), ("approved_title", "Approved by: job title"),
]
PRODUCT = [
    ("ref_prefix", "Reference prefix"), ("module_type", "Module type"),
    ("tilt_angle", "Tilt angle (degrees)"), ("inverter_warranty", "Inverter warranty"),
    ("system_warranty", "System integration warranty"),
    ("module_warranty_1", "Module warranty, line 1"),
    ("module_warranty_2", "Module warranty, line 2"),
]
TERMS = [
    ("terms", "Terms (one per line)"), ("scope_text", "Scope"),
    ("completion_text", "Completion"), ("warranty_text", "Warranty"),
]
RULES = [
    ("Warnings", [
        ("payment_grace_days", "Days a payment stays 'Due' before it becomes Overdue"),
        ("stage_days_limit", "A project is stuck after more than this many days in one stage"),
        ("service_overdue_days", "A service ticket is overdue when open more than this many days"),
    ]),
    ("AMC (used for AMCs and renewals created from now on)", [
        ("amc_interval_months", "A service visit every how many months"),
        ("amc_free_years", "Free AMC period after handover (years)"),
    ]),
    ("Quotation (used for new quotations, or when kW is changed)", [
        ("pay_advance", "Payment split: Advance %"),
        ("pay_delivery", "Payment split: On delivery %"),
        ("pay_commission", "Payment split: After commissioning %"),
        ("units_per_kw", "Units per month for each kW"),
        ("area_per_kw", "Area needed for each kW (sq ft)"),
        ("gen_per_kw", "Generation per day for each kW (units)"),
        ("panel_watts", "Watts of one panel"),
        ("validity_days", "Quotation validity (days)"),
        ("ref_first_number", "First reference number of a year"),
    ]),
]


def show():
    ui.header("Settings", "Staff, lists, rules and company details.")
    slot = st.empty()
    message = st.session_state.pop("message", None)
    if message:
        slot.success(message)

    settings = quotation_data.get_settings()
    staff, contacts, value_lists, rules, company, materials, fixes, imports = st.tabs(
        nav.TABS, key="settings_tab", on_change="rerun")
    with staff:
        people_pages.show_staff()
    with contacts:
        people_pages.show_contacts()
    with value_lists:
        show_lists()
    with rules:
        show_rules(settings)
    with company:
        show_company(settings)
    with materials:
        show_materials(settings)
    with fixes:
        show_missing_amcs()
        st.divider()
        people_pages.show_fix_names()
    with imports:
        import_page.show_tab()


def _save(values, done):
    try:
        quotation_data.save_settings(values)
    except ValueError as problem:
        st.error(str(problem))
    else:
        st.session_state["message"] = done
        st.rerun()


def _attempt(action, success):
    try:
        result = action()
    except ValueError as problem:
        st.error(str(problem))
    else:
        st.session_state["list_form"] = st.session_state.get("list_form", 0) + 1
        st.session_state["message"] = success(result) if callable(success) else success
        st.rerun()


def _text_form(name, settings, groups, long=()):
    """One form with a Save button. 'groups' is a list of (heading, boxes)."""
    with st.form(f"settings_{name}"):
        values = {}
        for heading, boxes in groups:
            st.markdown(f"**{heading}**")
            for k, label in boxes:
                if k in SETTING_NAMES:  # names come from the Staff list
                    values[k] = staff_box(label, f"set_{k}_{settings[k]}", settings[k])
                else:
                    values[k] = st.text_input(label, value=settings[k], key=f"set_{k}_{settings[k]}")
        for k, label in long:
            values[k] = st.text_area(label, value=settings[k], height=150)
        saved = st.form_submit_button(f"Save {name}", type="primary")
    if saved:
        _save(values, "Settings saved.")


# ------------------------------------------------------------------ lists

def show_lists():
    st.caption("These fill the dropdowns across the app. Staff and contacts have their own tabs.")
    name = st.selectbox(
        "Which list?", list(lists.LISTS), key="list_name", format_func=lambda n: lists.LISTS[n][0])
    values = lists.rows(name)
    number = st.session_state.get("list_form", 0)
    if values:
        ui.table(["Value", "Status"],
                 [[ui.esc(r["name"]), ui.badge(r["status"])] for r in values])
    else:
        st.info("This list is empty.")

    left, right = st.columns([3, 1], vertical_alignment="bottom")
    new = left.text_input("New value", key=f"new_value_{name}_{number}")
    if right.button("➕ Add", key="add_value", type="primary"):
        _attempt(lambda: lists.add(name, new), lambda v: f"Added '{v}'.")

    if not values:
        return
    st.markdown("**Rename or deactivate**")
    by_id = {r["id"]: r for r in values}
    chosen = st.selectbox(
        "Which value?", list(by_id), key=f"value_{name}", format_func=lambda i: by_id[i]["name"])
    row = by_id[chosen]
    if lists.is_protected(row):
        st.info("The app needs this value (closing a Routine ticket completes the AMC visit), "
                "so it cannot be changed.")
        return
    key = f"{chosen}_{row['name']}_{row['status']}"
    renamed = st.text_input("Name", value=row["name"], key=f"rename_{key}")
    states = ["Active", "Inactive"]
    status = st.selectbox(
        "Status", states, index=states.index(row["status"]), key=f"value_status_{key}")
    st.caption("A new name is also written on every record that uses the old one.")
    save_box, delete_box = st.columns(2)
    if save_box.button("Save value", key="save_value"):
        _attempt(lambda: lists.save(chosen, renamed, status),
                 lambda n: "Saved." + (f" {n} record(s) updated." if n else ""))
    if lists.is_used(row):
        delete_box.caption("Used in records, so it cannot be deleted.")
    elif delete_box.button("🗑️ Delete (not used)", key="delete_value"):
        _attempt(lambda: lists.delete(chosen), f"Deleted '{row['name']}'.")


# ------------------------------------------------------------------ rules and company

def show_rules(settings):
    st.caption("The numbers the app works with. Records already saved do not change, "
               "but warnings follow the new numbers at once.")
    _text_form("rules", settings, RULES)


def show_company(settings):
    st.caption("Company details are used on every PDF made from now on. "
               "Names, texts and warranties are used for new quotations.")
    _text_form("company", settings, [("Company", COMPANY), ("Bank details", BANK)])
    _text_form("quotation defaults", settings,
               [("People", PEOPLE), ("Product and warranty", PRODUCT)], TERMS)
    _picture("logo", "Logo (shown on the cover page, beside 'From')", settings)
    _picture("payment_qr", "Payment QR (next to the bank details)", settings)
    st.divider()
    show_template(settings)


def show_template(settings):
    st.markdown("**Proposal template file (Word .docx)**")
    path = proposal.template_path(settings)
    own = path != proposal.TEMPLATE
    st.caption(f"In use: {'your uploaded file ' + path.name if own else 'the original template'}")
    st.download_button(
        "⬇️ Download the template in use", data=path.read_bytes(), file_name=path.name,
        on_click="ignore", key="download_template")
    number = st.session_state.get("template_upload", 0)
    upload = st.file_uploader("Upload a changed template", type=["docx"], key=f"template_{number}")
    st.caption("Keep the {{ markers }} as they are. {{ company_email }} can be added to show "
               "the email. The original file is never overwritten.")
    if upload and st.button("Use this template", key="use_template"):
        try:
            name, warning = proposal.save_template(upload.getvalue())
        except ValueError as problem:
            st.error(str(problem))
        else:
            st.session_state["template_upload"] = number + 1
            _save({"template_file": name}, f"New template saved. {warning}")
    if own and st.button("Go back to the original template", key="original_template"):
        _save({"template_file": ""}, "Using the original template.")


def _picture(key, label, settings):
    st.markdown(f"**{label}**")
    if settings[key]:
        st.image(base64.b64decode(settings[key]), width=200)
        if st.button("Remove", key=f"remove_{key}"):
            _save({key: ""}, "Picture removed.")
    else:
        st.caption("None uploaded. A dummy is used." if key == "payment_qr" else "None uploaded.")
    round_number = st.session_state.get(f"upload_{key}", 0)
    upload = st.file_uploader(
        "Choose a PNG or JPG picture", type=["png", "jpg", "jpeg"], key=f"{key}_{round_number}"
    )
    if upload and st.button("Save picture", key=f"save_{key}"):
        try:
            picture = Image.open(upload)
            picture.thumbnail((800, 800))
            out = io.BytesIO()
            picture.convert("RGBA").save(out, "PNG")
        except (OSError, ValueError, Image.DecompressionBombError):
            st.error("That file could not be read as a picture.")
        else:
            st.session_state[f"upload_{key}"] = round_number + 1
            _save({key: base64.b64encode(out.getvalue()).decode()}, "Picture saved.")


# ------------------------------------------------------------------ materials

def show_materials(settings):
    st.caption(
        "New quotations start with these items. 'All' means every system type. Leave 'From kW' "
        "and 'To kW' empty for every size. {kw} becomes the system size and {panels} the "
        "panel count. Brands come from Settings → Lists."
    )
    saved = quotation_data.get_default_items()
    columns = ["system_type", "kw_from", "kw_to"] + quotation_data.BOQ_KEYS
    frame = pd.DataFrame(saved, columns=columns, dtype=object)
    frame = frame.astype({"kw_from": float, "kw_to": float})
    frame["brand"] = frame["brand"].map(lambda b: b or None)
    edited = st.data_editor(
        frame,
        num_rows="dynamic",
        hide_index=True,
        column_config={
            "system_type": st.column_config.SelectboxColumn(
                "System type", default="All",
                options=["All"] + lists.options("system_type", *[r["system_type"] for r in saved
                                                                  if r["system_type"] != "All"])),
            "kw_from": st.column_config.NumberColumn("From kW", min_value=0.0),
            "kw_to": st.column_config.NumberColumn("To kW", min_value=0.0),
            "item": st.column_config.TextColumn("Item", width="large"),
            "brand": st.column_config.SelectboxColumn(
                "Brand", options=lists.options("brand", *[r["brand"] for r in saved])),
            "make": st.column_config.TextColumn("Make / model", width="medium"),
            "qty": st.column_config.TextColumn("Quantity"),
            "remark": st.column_config.TextColumn("Remark", width="medium"),
        },
        key="default_items",
    )
    if st.button("Save default items", type="primary"):
        try:
            rows = [
                {k: (None if pd.isna(v) else v) for k, v in r.items()}
                for r in edited.to_dict("records")
            ]
            quotation_data.save_default_items(rows)
        except ValueError as problem:
            st.error(str(problem))
        else:
            del st.session_state["default_items"]
            st.session_state["message"] = "Default items saved."
            st.rerun()

    st.markdown("**Default customer scope items**")
    scope = pd.DataFrame(json.loads(settings["scope_defaults"]), columns=["name", "amount"])
    scope = scope.astype({"name": object, "amount": float})
    edited_scope = st.data_editor(
        scope,
        num_rows="dynamic",
        hide_index=True,
        column_config={
            "name": st.column_config.TextColumn("Item", width="large"),
            "amount": st.column_config.NumberColumn("Amount (₹)", min_value=0.0),
        },
        key="default_scope",
    )
    if st.button("Save scope items"):
        try:
            rows = [
                {k: (None if pd.isna(v) else v) for k, v in r.items()}
                for r in edited_scope.to_dict("records")
            ]
            clean = quotation_data.clean_scope(rows)
        except ValueError as problem:
            st.error(str(problem))
        else:
            del st.session_state["default_scope"]
            _save({"scope_defaults": json.dumps(clean)}, "Scope items saved.")


# ------------------------------------------------------------------ data fixes

def show_missing_amcs():
    st.subheader("Create missing AMCs")
    missing = amc_data.projects_missing_amc()
    if missing:
        st.warning(f"Handed-over project(s) without an AMC: {', '.join(p['code'] for p in missing)}")
    if st.button("Create missing AMCs", disabled=not missing,
                 type="primary" if missing else "secondary"):
        _attempt(amc_data.create_missing_amcs,
                 lambda made: f"Created {', '.join(made) or 'nothing'}.")
    if not missing:
        st.caption("Every handed-over project already has an AMC.")
