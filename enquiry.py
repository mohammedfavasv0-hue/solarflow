"""The Enquiry page: list, follow-ups, add, edit, notes, status and quotations."""

import hashlib
from datetime import date

import streamlit as st

import ui
import database
import lists
import nav
import quotation_data
from people_widgets import contact_box, filter_box, staff_box
from excel_export import to_excel


FOLLOW_TAB = "⏰ Follow-ups"
ADD_TAB = "➕ Add enquiry"


def show():
    ui.header("Enquiry", "Everyone who asked about a solar system, and where they stand.",
              ("➕ Add enquiry", ui.go_to), "enquiry", ("enquiry_tab", ADD_TAB))

    # A success message saved just before the page refreshed.
    # The empty slot is always there, so the tabs below do not jump when a message appears.
    slot = st.empty()
    message = st.session_state.pop("message", None)
    if message:
        slot.success(message)

    show_summary_cards()
    show_banner()

    list_tab, follow_tab, add_tab = st.tabs(
        ["📋 All enquiries", FOLLOW_TAB, ADD_TAB], key="enquiry_tab", on_change="rerun"
    )
    with add_tab:
        show_add_form()
    with follow_tab:
        show_follow_ups()
    with list_tab:
        show_list()
    nav.settings_links("enquiry", nav.LISTS, nav.STAFF, nav.CONTACTS)


def show_summary_cards():
    summary = database.get_summary()
    ui.cards([
        ("Enquiries this month", summary["this_month"], "Recorded this month"),
        ("Confirmed", summary["confirmed"], "All time", "green"),
        ("Lost", summary["lost"], "All time"),
        ("Conversion rate", f"{summary['conversion']:.0f}%",
         "Confirmed out of all enquiries ever recorded"),
    ])


def show_banner():
    due_today, overdue = database.get_follow_ups()
    if due_today or overdue:
        ui.banner(
            "enquiry", f"Follow-ups: {len(due_today)} due today, {len(overdue)} overdue.",
            "See follow-ups", ui.go_to, ("enquiry_tab", FOLLOW_TAB))


def show_follow_ups():
    due_today, overdue = database.get_follow_ups()
    for title, rows, empty in [
        ("Overdue", overdue, "Nothing is overdue."),
        ("Due today", due_today, "Nothing is due today."),
    ]:
        st.subheader(f"{title} ({len(rows)})")
        if not rows:
            st.caption(empty)
            continue
        ui.table(
            ["ID", "Customer", "Phone", "Follow-up date", "Next action", "Handled by", "Status"],
            [
                [
                    ui.esc(r["code"]), ui.esc(r["customer"]), ui.esc(r["phone"]),
                    ui.red_if(title == "Overdue", ui.day(r["follow_up_date"])),
                    ui.esc(r["next_action"]), ui.esc(r["handled_by"]), ui.badge(r["status"]),
                ]
                for r in rows
            ],
        )
    st.caption(
        "Confirmed and Lost enquiries are not shown. After you follow up, open the enquiry, "
        "go to Edit, and set the next date (or clear it)."
    )


def show_add_form():
    # Boxes are emptied only after a successful save, so a mistake does not wipe your typing
    number = st.session_state.get("form_number", 0)

    # not an st.form, so that "Add new contact" can open its boxes straight away
    with st.container(border=True):
        fields = enquiry_fields(f"add_{number}", {})
        saved, anyway = save_buttons("add", "Save enquiry")

    def save():
        code = database.add_enquiry(fields)
        st.session_state["form_number"] = number + 1
        st.session_state["message"] = f"Saved! New enquiry ID is {code}."

    if saved or anyway:
        save_with_phone_check("add", fields, anyway, save)
    show_phone_warning("add")


def enquiry_fields(prefix, current):
    """The boxes used for both adding and editing. 'current' holds the saved values."""

    def text(column, label, widget=st.text_input):
        return widget(label, value=current.get(column) or "", key=f"{prefix}_{column}")

    def choose(column, label, list_name, blank=True):
        saved = current.get(column) or ""
        options = ([""] if blank else []) + lists.options(list_name, saved)
        return st.selectbox(
            label,
            options,
            index=options.index(saved) if saved in options else 0,
            format_func=lambda option: option or "Not set",
            key=f"{prefix}_{column}",
        )

    fields = {}
    st.markdown("**Customer**")
    left, right = st.columns(2)
    with left:
        fields["customer"] = text("customer", "Customer name *")
        fields["phone"] = text("phone", "Phone *")
        fields["email"] = text("email", "Email")
    with right:
        fields["customer_type"] = choose("customer_type", "Customer type", "customer_type")
        fields["business_type"] = choose("business_type", "Business type", "business_type")
        fields["source"] = choose("source", "Source", "source", blank=False)
    fields["address"] = text("address", "Full address", st.text_area)

    st.markdown("**System**")
    left, right = st.columns(2)
    with left:
        fields["site"] = text("site", "Site / location")
        fields["site_area"] = choose("site_area", "Site area", "site_area")
        fields["kw"] = st.number_input(
            "System size (kW) *",
            min_value=0.0,
            step=0.5,
            value=float(current.get("kw") or 0),
            key=f"{prefix}_kw",
        )
    with right:
        fields["system_type"] = choose("system_type", "System type", "system_type")

    st.markdown("**People**")
    first, second, third = st.columns(3)
    with first:
        fields["recorded_by"] = staff_box(
            "Recorded by", f"{prefix}_recorded_by", current.get("recorded_by"))
    with second:
        fields["handled_by"] = staff_box(
            "Handled by", f"{prefix}_handled_by", current.get("handled_by"))
    with third:
        fields["care_of"] = contact_box(
            "Care of (person in charge of the project)", f"{prefix}_care_of",
            current.get("care_of"))

    st.markdown("**Follow-up**")
    left, right = st.columns([1, 2])
    with left:
        saved_date = current.get("follow_up_date")
        fields["follow_up_date"] = st.date_input(
            "Follow-up date",
            value=date.fromisoformat(saved_date) if saved_date else None,
            min_value=date(2000, 1, 1),
            max_value=date(2100, 12, 31),
            format="DD/MM/YYYY",
            key=f"{prefix}_follow_up_date",
        )
    with right:
        fields["next_action"] = text("next_action", "Next action")
    if current:  # editing; a new enquiry has no site visit yet
        visit = current.get("site_visit_date")
        fields["site_visit_date"] = st.date_input(
            "Site visit date",
            value=date.fromisoformat(visit) if visit else None,
            min_value=date(2000, 1, 1),
            max_value=date(2100, 12, 31),
            format="DD/MM/YYYY",
            key=f"{prefix}_site_visit_date",
        )
    return fields


def save_buttons(name, label):
    """The normal save button, plus 'Save anyway' after a duplicate phone warning."""
    saved = st.button(label, type="primary", key=f"save_button_{name}")
    anyway = False
    if st.session_state.get(f"duplicate_{name}"):
        anyway = st.button("Save anyway", key=f"anyway_{name}")
    return saved, anyway


def save_with_phone_check(name, fields, anyway, save, ignore_id=None, old_phone=None):
    """Save, but stop once to warn if another enquiry already has this phone number."""
    warned = f"duplicate_{name}"
    try:
        clean = database.check_enquiry(fields)
        key = database.phone_key(clean["phone"])
        # When editing, only warn if the phone number was actually changed
        changed = old_phone is None or key != database.phone_key(old_phone)
        confirmed = anyway and st.session_state.get(warned, {}).get("key") == key
        matches = database.find_by_phone(clean["phone"], ignore_id) if changed else []
        if matches and not confirmed:
            who = ", ".join(f"{r['code']} ({r['customer']})" for r in matches)
            st.session_state[warned] = {"key": key, "who": who}
        else:
            save()
            st.session_state.pop(warned, None)
    except ValueError as problem:
        st.error(str(problem))
    else:
        st.rerun()


def show_phone_warning(name):
    warning = st.session_state.get(f"duplicate_{name}")
    if warning:
        st.warning(
            f"This phone number already exists in: {warning['who']}. "
            "**Nothing is saved yet.** Press **Save anyway** to save it, "
            "or correct the number and save again."
        )


def show_list():
    with st.container(key="filters_enquiry"):
        search_box, status_box = st.columns([2, 1])
        search = search_box.text_input("Search (ID, customer, phone, site, email, address or staff)")
        status = status_box.selectbox("Status filter", ["All"] + database.ENQUIRY_STATUSES)

        staff_column, source_box, from_box, to_box = st.columns(4)
        handled_by = filter_box(
            "Handled by", database.get_staff_names(), "handled_filter", where=staff_column)
        source = source_box.selectbox("Source filter", ["All"] + lists.everything("source"))
        date_from = from_box.date_input("Created from", value=None, format="DD/MM/YYYY")
        date_to = to_box.date_input("Created to", value=None, format="DD/MM/YYYY")
    if date_from and date_to and date_from > date_to:
        st.warning("'Created from' is after 'Created to'. Please swap the dates.")
        return

    rows = database.get_enquiries(search, status, handled_by, source, date_from, date_to)
    if not rows:
        st.warning("No enquiries match. Try a different search or filter.")
        return

    table = [table_row(r) for r in rows]
    with ui.download_row():
        st.download_button(
            "⬇️ Download Excel",
            data=to_excel(table, "Enquiries"),
            file_name=f"enquiries-{date.today().isoformat()}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            on_click="ignore",
        )
    show_table(rows)
    ui.grid(table, "All columns (sortable table)")

    show_one_enquiry(rows)


def show_table(rows):
    today = date.today().isoformat()

    def cells(r):
        late = (r["follow_up_date"] and r["follow_up_date"] < today
                and r["status"] not in database.LOCKED_STATUSES)
        return [
            ui.esc(r["code"]), ui.esc(f"{r['customer']}\n{r['phone']}"),
            ui.esc(f"{r['kw'] or 0:g}"), ui.badge(r["status"]),
            ui.red_if(late, ui.day(r["follow_up_date"])), ui.esc(r["handled_by"]),
            ui.esc(r["quotation_codes"]), ui.esc(project_label(r)), ui.esc(ui.day(r["created_on"])),
        ]

    ui.pages("enquiry", rows, "enquiries",
             ["ID", "Customer and phone", "kW", "Status", "Follow-up", "Handled by",
              "Quotations", "Project", "Created"], cells)


def table_row(r):
    """One enquiry as it appears in the list and in the Excel file."""
    return {
        "ID": r["code"],
        "Customer": r["customer"],
        "Phone": r["phone"],
        "Site": r["site"] or "",
        "Site area": r["site_area"] or "",
        "kW": r["kw"],
        "Source": r["source"],
        "Status": r["status"],
        "Site visit date": r["site_visit_date"] or "",
        "Quotations": r["quotation_codes"] or "",
        "Project": project_label(r),
        "Follow-up date": r["follow_up_date"] or "",
        "Next action": r["next_action"] or "",
        "Lost reason": r["lost_reason"] or "",
        "Care of": r["care_of"] or "",
        "Handled by": r["handled_by"] or "",
        "Recorded by": r["recorded_by"] or "",
        "Customer type": r["customer_type"] or "",
        "Business type": r["business_type"] or "",
        "System type": r["system_type"] or "",
        "Email": r["email"] or "",
        "Address": r["address"] or "",
        "Created": r["created_on"],
    }


def project_label(r):
    if not r["project_code"]:
        return ""
    return r["project_code"] + ("" if r["project_quotation_id"] else " (no quotation)")


def show_one_enquiry(rows):
    """Pick one enquiry, then update its status, edit it or add notes."""
    st.subheader("Open an enquiry")
    by_id = {r["id"]: r for r in rows}
    chosen_id = st.selectbox(
        "Which enquiry?",
        list(by_id),
        format_func=lambda i: f"{by_id[i]['code']} - {by_id[i]['customer']}",
        key="chosen_enquiry",
    )
    current = by_id[chosen_id]

    show_quotations(chosen_id, current)

    if current["status"] in database.LOCKED_STATUSES:
        show_locked_enquiry(chosen_id, current)
        return

    status_tab, edit_tab, notes_tab = st.tabs(["🔄 Update status", "✏️ Edit", "📝 Notes"])
    with status_tab:
        show_status_update(chosen_id, current)
    with edit_tab:
        show_edit_form(chosen_id, current)
    with notes_tab:
        show_notes(chosen_id, current)


def open_quotation(quotation_id):
    # Runs before the page is redrawn, so the left menu can still be changed
    st.session_state["menu"] = "Quotation"
    st.session_state["open_quotation"] = quotation_id


def show_quotations(chosen_id, current):
    quotations = quotation_data.get_quotations(enquiry_id=chosen_id)
    st.markdown(f"**Quotations of {current['code']}:** {current['quotation_codes'] or 'none yet'}")
    for q in reversed(quotations):
        text_box, button_box = st.columns([4, 1])
        line = (f"{q['code']} · Option {q['option_letter']} · Version {q['version']} · "
                f"{ui.rupees(q['total'])}")
        with text_box:
            ui.show_badges(f"<span>{ui.esc(line)}</span>", ui.badge(q["status"]))
        button_box.button(
            "Open", key=f"open_{q['id']}", on_click=open_quotation, args=(q["id"],)
        )

    if current["status"] in database.LOCKED_STATUSES:
        return
    if current["status"] in database.QUOTE_READY_STATUSES:
        if st.button("🧾 Create quotation", key=f"quote_{chosen_id}"):
            create_quotation(chosen_id, current)
        return

    st.info(
        "🏠 Do the site visit first: in **Update status**, choose **Site Visit** and set "
        "the date. Then the Create quotation button appears."
    )
    key = f"{chosen_id}_{current['status']}"
    if st.checkbox("Override: create a quotation without a site visit", key=f"early_{key}"):
        staff = staff_box("Your name *", f"early_staff_{key}")
        reason = st.text_input("Reason for skipping the site visit *", key=f"early_why_{key}")
        if st.button("🧾 Create quotation anyway", key=f"quote_{chosen_id}"):
            create_quotation(chosen_id, current, reason, staff)


def create_quotation(chosen_id, current, reason="", staff=""):
    try:
        _, code = quotation_data.create_quotation(chosen_id, reason, staff)
    except ValueError as problem:
        st.error(str(problem))
    else:
        st.session_state["message"] = (
            f"Created {code} from {current['code']}. Press 'Open' next to it to fill it in."
        )
        st.rerun()


def show_locked_enquiry(chosen_id, current):
    if current["status"] == "Lost":
        st.error(f"🔒 **{current['code']}** is Lost. It is locked, so only notes can be added.")
        st.text(f"Reason: {current['lost_reason'] or 'not recorded'}")
    else:
        st.info(
            f"🔒 **{current['code']}** is Confirmed. Project number: "
            f"**{project_label(current) or 'none'}**. It is locked, so only notes can be added."
        )
    with st.expander("See all details"):
        st.table([{"Field": k, "Value": ui.shown(k, v)} for k, v in table_row(current).items()])
    show_notes(chosen_id, current)


def show_edit_form(chosen_id, current):
    st.caption(f"Editing {current['code']}, created {ui.day(current['created_on'])}")
    # If the saved record changes, the key changes, so the boxes show the latest values
    version = hashlib.md5(repr(sorted(current.items())).encode()).hexdigest()[:8]
    prefix = f"edit_{chosen_id}_{version}"
    name = f"edit_{chosen_id}"

    with st.container(border=True):
        fields = enquiry_fields(prefix, current)
        st.caption("To change the status, use the Update status tab.")
        saved, anyway = save_buttons(name, "Save changes")

    def save():
        database.update_enquiry(chosen_id, fields)
        st.session_state["message"] = f"Changes to {current['code']} saved."

    if saved or anyway:
        save_with_phone_check(name, fields, anyway, save, chosen_id, current["phone"])
    show_phone_warning(name)


def show_notes(chosen_id, current):
    number = st.session_state.get("note_number", 0)
    with st.form(f"note_{chosen_id}_{number}"):
        note = st.text_area("New note *", key=f"note_text_{chosen_id}_{number}")
        staff = staff_box("Staff name *", f"note_staff_{chosen_id}_{number}")
        saved = st.form_submit_button("Add note", type="primary")

    if saved:
        try:
            database.add_note(chosen_id, note, staff)
        except ValueError as problem:
            st.error(str(problem))
        else:
            st.session_state["note_number"] = number + 1
            st.session_state["message"] = f"Note added to {current['code']}."
            st.rerun()

    notes = database.get_notes(chosen_id)
    st.markdown(f"**History of {current['code']}** (newest first)")
    if not notes:
        st.caption("No notes yet.")
    for item in notes:
        with st.container(border=True):
            # st.text shows exactly what was typed, without treating symbols as formatting
            st.text(f"{ui.day(item['created_at'])}  |  {item['staff_name']}")
            st.text(item["note"])


def show_status_update(chosen_id, current):
    ui.show_badges("<span>Current status:</span>", ui.badge(current["status"]))

    st.caption(" → ".join(database.ENQUIRY_STATUSES[:-1]) + "  (or Lost). "
               "Quoted and Confirmed are set by quotations.")

    # The key includes the enquiry and its status, so boxes never carry over to another record
    key = f"{chosen_id}_{current['status']}"
    choices = [
        s for s in database.ENQUIRY_STATUSES
        if s in database.MANUAL_STATUSES or s == current["status"]
    ]
    new_status = st.selectbox(
        "New status", choices, index=choices.index(current["status"]), key=f"status_{key}"
    )

    reason, visit, understood = "", None, True
    if new_status == "Site Visit":
        saved = current["site_visit_date"]
        visit = st.date_input(
            "Site visit date *",
            value=date.fromisoformat(saved) if saved else None,
            min_value=date(2000, 1, 1),
            max_value=date(2100, 12, 31),
            format="DD/MM/YYYY",
            key=f"visit_{key}",
        )
    if new_status == "Lost":
        reason = st.text_input("Why was it lost? *", key=f"reason_{key}")
        still_open = [
            q["code"] for q in quotation_data.get_quotations(enquiry_id=chosen_id)
            if q["status"] in quotation_data.OPEN_STATUSES
        ]
        if still_open:
            st.warning(f"These open quotations will become Rejected: {', '.join(still_open)}")
        understood = st.checkbox(
            "I understand a Lost enquiry is locked for good: only notes can be added",
            key=f"sure_{key}",
        )

    if st.button("Update status", type="primary"):
        try:
            if not understood:
                raise ValueError("Please tick the box to confirm.")
            database.update_enquiry_status(chosen_id, new_status, reason, visit)
        except ValueError as problem:
            st.error(str(problem))
        else:
            st.session_state["message"] = f"{current['code']} is now {new_status}."
            st.rerun()
