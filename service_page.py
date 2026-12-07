"""The Service page: summary cards, board, table, new ticket and one page per ticket."""

import hashlib
from datetime import date

import pandas as pd
import streamlit as st

import lists
import nav
import service_data
import ui
from excel_export import to_excel
from people_widgets import filter_box, staff_box


rupees = ui.rupees


# ------------------------------------------------------------------ moving around
# These are used as button callbacks, also by the Projects and AMC pages.

def open_ticket(ticket_id):
    st.session_state["menu"] = "Service"
    st.session_state["ticket_page"] = ticket_id
    st.session_state.pop("ticket_draft", None)


def raise_ticket(project_id, amc_id=None, visit_id=None):
    """Open the new-ticket form with the project, AMC and visit already filled in."""
    st.session_state["menu"] = "Service"
    st.session_state.pop("ticket_page", None)
    number = st.session_state.get("draft_number", 0) + 1
    st.session_state["draft_number"] = number
    st.session_state["ticket_draft"] = {
        "project_id": project_id, "amc_id": amc_id, "visit_id": visit_id}


def back():
    st.session_state.pop("ticket_page", None)
    st.session_state.pop("ticket_draft", None)


def ticket_buttons(tickets, where):
    """A short list of tickets with a button to open each (used on other pages)."""
    for t in tickets:
        box, text = st.columns([1, 5])
        box.button(t["code"], key=f"{where}_{t['id']}", on_click=open_ticket, args=(t["id"],))
        text.text(f"{t['status']} | {t['issue_type']} | {t['priority']} | {ui.day(t['reported_on'])} | "
                  f"{t['charge']}" + (f" {rupees(t['total'])} {t['payment_status']}"
                                      if t["charge"] == "Paid" else ""))


def attempt(action, success):
    """Run a save. Show the problem, or show the success message after refreshing."""
    try:
        result = action()
    except ValueError as problem:
        st.error(str(problem))
        return
    st.session_state["service_form"] = st.session_state.get("service_form", 0) + 1
    st.session_state["message"] = success(result) if callable(success) else success
    st.rerun()


# ------------------------------------------------------------------ front page

def show():
    tickets = service_data.all_tickets()
    drafting = "ticket_draft" in st.session_state
    chosen = next((t for t in tickets if t["id"] == st.session_state.get("ticket_page")), None)
    front = not drafting and not chosen
    ui.header("Service", "Repairs and routine visits, from report to closing.",
              ("➕ New ticket", raise_ticket) if front else None, "service", (None,))
    slot = st.empty()
    message = st.session_state.pop("message", None)
    if message:
        slot.success(message)

    if drafting:
        show_new(st.session_state["ticket_draft"])
        return
    if chosen:
        show_ticket(chosen)
        return

    show_summary_cards(tickets)
    show_banner(tickets)
    if not tickets:
        st.info("No service tickets yet.")
    else:
        table_tab, board_tab = st.tabs(["📋 Table", "🗂️ Board"])
        with table_tab:
            show_table(tickets)
        with board_tab:
            show_board(tickets)
    nav.settings_links("service", nav.LISTS, nav.STAFF, nav.RULES)


def show_summary_cards(tickets):
    totals = service_data.summary(tickets)
    limit = service_data.overdue_limit()
    average = totals["average_days"]
    average = "-" if average is None else f"{average:.1f}"
    ui.cards([
        ("Open tickets", totals["open"], f"Not closed. {totals['closed_this_month']} closed this month"),
        ("Overdue tickets", totals["overdue"], f"Open more than {limit} days",
         "red" if totals["overdue"] else None),
        ("Total billed", rupees(totals["billed"]), f"Average days to close: {average}"),
        ("Payment pending", rupees(totals["pending"]), "Billed, not received",
         "red" if totals["pending"] else None),
    ])


def show_banner(tickets):
    overdue = [t for t in tickets if t["overdue"]]
    today = date.today().isoformat()
    visits = [t for t in tickets if t["status"] != "Closed" and t["planned_date"] == today]
    if overdue or visits:
        first = (overdue or visits)[0]
        ui.banner(
            "service", f"{len(overdue)} overdue ticket(s), {len(visits)} visit(s) planned today.",
            f"Open {first['code']}", open_ticket, (first["id"],))


def show_board(tickets):
    st.caption("Press a ticket number to open it. The Closed column shows the newest 20.")
    for column, status in zip(st.columns(len(service_data.STATUSES)), service_data.STATUSES):
        mine = [t for t in tickets if t["status"] == status]
        with column:
            ui.show_badges(ui.badge(status), f"<strong>{len(mine)}</strong>")
            for t in mine[:20] if status == "Closed" else mine:
                with st.container(border=True, key=f"panel_ticket_{t['id']}"):
                    st.button(t["code"], key=f"card_{t['id']}", on_click=open_ticket,
                              args=(t["id"],), width="stretch")
                    age = (f"{t['days_open']} day(s) "
                           f"{'to close' if status == 'Closed' else 'open'}")
                    pills = [ui.priority_badge(t["priority"])]
                    if t["overdue"]:
                        pills.append(ui.badge("Overdue"))
                    st.html(
                        f'<div class="sf-project"><strong>{ui.esc(t["customer"])}</strong><br>'
                        f'{ui.esc(t["issue_type"])}<br>'
                        f'<span class="sf-muted">Technician {ui.esc(t["technician"] or "-")}</span><br>'
                        f'<span class="sf-muted">Planned '
                        f'{ui.esc(ui.day(t["planned_date"]) or "-")}</span><br>'
                        f"{ui.red_if(t['overdue'], age)}</div>"
                        f'<div class="sf-row">{"".join(pills)}</div>')


def table_row(t):
    return {
        "Ticket no.": t["code"],
        "Date reported": t["reported_on"],
        "Customer": t["customer"],
        "Phone": t["phone"] or "",
        "Site": t["site"] or "",
        "Project no.": t["project_code"] or "",
        "AMC no.": t["amc_code"] or "",
        "AMC visit": str(t["visit_no"] or ""),
        "Issue type": t["issue_type"],
        "Priority": t["priority"],
        "Description": t["description"] or "",
        "Reported by": t["reported_by"] or "",
        "Technician": t["technician"] or "",
        "Planned visit": t["planned_date"] or "",
        "Status": t["status"],
        "Overdue": "Yes" if t["overdue"] else "",
        "Days open": t["days_open"],
        "Closed date": t["closed_date"] or "",
        "Resolution notes": t["resolution_notes"] or "",
        "Free / Paid": t["charge"],
        "Parts used": "; ".join(
            f"{p['name']} x {p['quantity']:g} @ {p['cost']:g}" for p in t["parts"]),
        "Service charge (₹)": t["service_charge"],
        "Total (₹)": t["total"],
        "Payment": t["payment_status"] or "",
        "Received on": t["received_date"] or "",
    }


def show_table(tickets):
    months = sorted({t["reported_on"][:7] for t in tickets}, reverse=True)
    with st.container(key="filters_service"):
        search = st.text_input(
            "Search (number, customer, phone, site, project, AMC, description or staff)",
            key="s_search")
        first, second, third = st.columns(3)
        status = first.selectbox("Status", ["All"] + service_data.STATUSES, key="s_status")
        technician = filter_box(
            "Technician", [t["technician"] for t in tickets], "s_tech", technicians=True,
            where=second)
        issue = third.selectbox(
            "Issue type", ["All"] + lists.everything("issue_type"), key="s_issue")
        priority = first.selectbox(
            "Priority", ["All"] + service_data.PRIORITIES, key="s_priority")
        month = second.selectbox(
            "Month reported", ["All"] + months, key="s_month",
            format_func=lambda m: m if m == "All"
            else date.fromisoformat(m + "-01").strftime("%B %Y"))
        charge = third.selectbox("Free or Paid", ["All"] + service_data.CHARGES, key="s_charge")
    rows = service_data.filter_tickets(
        tickets, search, status, technician, issue, priority, month, charge)
    if not rows:
        st.warning("No tickets match. Try a different search or filter.")
        return
    table = [table_row(t) for t in rows]
    with ui.download_row():
        st.download_button(
            "⬇️ Download Excel", data=to_excel(table, "Service tickets"),
            file_name=f"service-tickets-{date.today().isoformat()}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            on_click="ignore")
    today = date.today().isoformat()

    def cells(t):
        missed = t["status"] != "Closed" and t["planned_date"] and t["planned_date"] < today
        status = ui.badge(t["status"]) + (ui.badge("Overdue") if t["overdue"] else "")
        return [
            ui.esc(t["code"]), ui.red_if(t["overdue"], ui.day(t["reported_on"])),
            ui.esc(t["customer"]), ui.esc(t["issue_type"]), ui.priority_badge(t["priority"]),
            ui.esc(t["technician"]), ui.red_if(missed, ui.day(t["planned_date"])),
            ui.red_if(t["overdue"], t["days_open"]),
            ui.esc(rupees(t["total"]) if t["charge"] == "Paid" else "Free"),
            f'<div class="sf-row">{status}</div>',
        ]

    ui.pages("service", rows, "tickets",
             ["Ticket", "Reported", "Customer", "Issue", "Priority", "Technician",
              "Planned visit", "Days open", "Charge", "Status"],
             cells, late=lambda t: t["overdue"], numbers=["Days open", "Charge"])
    ui.grid(table, "All columns (sortable table)")
    by_id = {t["id"]: t for t in rows}
    chosen = st.selectbox(
        "Open a ticket", list(by_id), key="s_open",
        format_func=lambda i: f"{by_id[i]['code']} - {by_id[i]['customer']}")
    st.button("Open", on_click=open_ticket, args=(chosen,), key="s_open_button")


# ------------------------------------------------------------------ ticket details boxes

def detail_boxes(key, current):
    """The boxes shared by 'new ticket' and 'edit ticket'. Returns what was typed."""
    projects = {p["id"]: p for p in service_data.get_projects()}
    ids = list(projects)
    project_id = st.selectbox(
        "Customer (from your projects) *", ids, key=f"project_{key}",
        index=ids.index(current["project_id"]) if current.get("project_id") in ids else None,
        placeholder="Choose a customer",
        format_func=lambda i: f"{projects[i]['customer']} - {projects[i]['code']}")
    if project_id is None:
        return None
    project = projects[project_id]
    # phone and site are copied from the project; a different project copies again
    unchanged = project_id == current.get("project_id")
    left, right = st.columns(2)
    copy = current if unchanged and "phone" in current else project
    phone = left.text_input("Phone", value=copy["phone"] or "", key=f"phone_{key}_{project_id}")
    site = right.text_input("Site", value=copy["site"] or "", key=f"site_{key}_{project_id}")
    amcs = {a["id"]: a for a in service_data.get_amcs(project_id)}
    options = [None] + list(amcs)
    wanted = current.get("amc_id") if unchanged else next(iter(amcs), None)
    amc_id = left.selectbox(
        "AMC (optional)", options, key=f"amc_{key}_{project_id}",
        index=options.index(wanted) if wanted in options else 0,
        format_func=lambda i: "None" if i is None else f"{amcs[i]['code']} ({amcs[i]['status']})")
    reported = right.date_input(
        "Date reported *", max_value=date.today(), format="DD/MM/YYYY", key=f"reported_{key}",
        value=date.fromisoformat(current["reported_on"]) if current.get("reported_on")
        else date.today())
    types = lists.options("issue_type", current.get("issue_type"))
    levels = service_data.PRIORITIES
    wanted_type = current.get("issue_type") or "Breakdown"
    issue = left.selectbox(
        "Issue type *", types, key=f"issue_{key}",
        index=types.index(wanted_type) if wanted_type in types else 0)
    priority = right.selectbox(
        "Priority *", levels, key=f"priority_{key}",
        index=levels.index(current.get("priority") or "Medium"))
    description = st.text_area(
        "Description *", value=current.get("description") or "", key=f"description_{key}")
    reported_by = staff_box("Reported by *", f"by_{key}", current.get("reported_by"))
    return dict(project_id=project_id, phone=phone, site=site, amc_id=amc_id,
                reported_on=reported, issue_type=issue, priority=priority,
                description=description, reported_by=reported_by)


def show_new(draft):
    st.button("← Cancel and go back", on_click=back)
    st.header("New service ticket")
    if not service_data.get_projects():
        st.info("A ticket needs a project. Confirm a quotation to create one first.")
        return
    current = {"project_id": draft["project_id"], "amc_id": draft["amc_id"]}
    visit = service_data.get_visit(draft["visit_id"]) if draft["visit_id"] else None
    if draft["project_id"]:
        if not draft["amc_id"]:
            current["amc_id"] = next(
                (a["id"] for a in service_data.get_amcs(draft["project_id"])), None)
    if visit:
        current.update(
            issue_type="Routine", priority="Medium",
            description=f"Routine service: {visit['amc_code']} visit {visit['visit_no']}, "
                        f"due {ui.day(visit['due_date'])}.")
        st.info(
            f"Raised from **{visit['amc_code']} visit {visit['visit_no']}**. If the ticket stays "
            "'Routine', closing it marks that visit Completed."
        )
        if visit["charge"] == "Paid":
            st.warning(
                f"This visit is already billed {rupees(visit['amount'])} on the AMC. Mark the "
                "ticket Paid only for extra work, or the customer is billed twice."
            )
    key = f"new{st.session_state.get('draft_number', 0)}"
    fields = detail_boxes(key, current)
    if fields is None:
        return
    left, right = st.columns(2)
    fields["technician"] = staff_box(
        "Assigned technician", f"tech_{key}", technicians=True, where=left)
    fields["planned_date"] = right.date_input(
        "Planned visit date", format="DD/MM/YYYY", key=f"planned_{key}",
        value=date.fromisoformat(visit["due_date"])
        if visit and visit["due_date"] >= date.today().isoformat() else None)
    if st.button("Create ticket", type="primary", key=f"create_{key}"):
        def act():
            ticket_id, code = service_data.create_ticket(fields, draft["visit_id"])
            st.session_state.pop("ticket_draft", None)
            st.session_state["ticket_page"] = ticket_id
            return code

        attempt(act, lambda code: f"Created ticket {code}.")


# ------------------------------------------------------------------ one ticket

def show_ticket(t):
    st.button("← Back to all tickets", on_click=back)
    ui.detail_header(
        t["code"], [ui.badge(t["status"]), ui.priority_badge(t["priority"]),
                    ui.badge("Overdue") if t["overdue"] else ""],
        t["customer"], f"{t['phone'] or 'no phone'}  ·  {t['site'] or 'no site'}",
        [
            ui.chip("Project", ui.esc(t["project_code"] or "none")),
            ui.chip("AMC", ui.esc((t["amc_code"] or "none")
                                  + (f" (visit {t['visit_no']})" if t["visit_no"] else ""))),
            ui.chip("Issue type", ui.esc(t["issue_type"])),
            ui.chip("Priority", ui.esc(t["priority"])),
            ui.chip("Days open", ui.esc(t["days_open"])),
        ])
    if t["overdue"]:
        st.warning("⚠️ This ticket is overdue.")
    closed = t["status"] == "Closed"
    if closed:
        st.success(
            f"🔒 Closed on {ui.day(t['closed_date'])}. Only notes and the payment can still change.")

    # the key follows the saved values, so the boxes are never out of date
    stamp = hashlib.md5(repr(sorted(t.items())).encode()).hexdigest()[:8]
    key = f"{t['id']}_{stamp}_{st.session_state.get('service_form', 0)}"
    work, cash, details, notes, history = st.tabs(
        ["🔧 Work and status", "💰 Money", "📄 Details", "📝 Notes", "🕘 Status history"])
    with work:
        show_work(t, key)
    with cash:
        show_money(t, key)
    with details:
        show_details(t, key)
    with notes:
        show_notes(t)
    with history:
        ui.plain_table(
            [{"Date and time": h["changed_at"], "From": h["from_status"] or "",
              "To": h["to_status"], "Staff": h["staff_name"]}
             for h in service_data.get_history(t["id"])])


def show_work(t, key):
    if t["status"] == "Closed":
        st.text(f"Technician: {t['technician'] or '-'}\n"
                f"Planned visit: {ui.day(t['planned_date']) or '-'}\n"
                f"Closed date: {ui.day(t['closed_date'])}\nResolution notes:\n{t['resolution_notes']}")
        return
    statuses = service_data.STATUSES
    left, right = st.columns(2)
    status = left.selectbox(
        "Status", statuses, index=statuses.index(t["status"]), key=f"status_{key}")
    technician = staff_box(
        "Assigned technician", f"technician_{key}", t["technician"], technicians=True,
        where=right)
    planned = left.date_input(
        "Planned visit date", format="DD/MM/YYYY", key=f"planned_{key}",
        value=date.fromisoformat(t["planned_date"]) if t["planned_date"] else None)
    staff = staff_box("Your name (needed to change the status)", f"staff_{key}", where=right)
    resolution = st.text_area(
        "Resolution notes" + (" *" if status == "Closed" else ""),
        value=t["resolution_notes"] or "", key=f"resolution_{key}")
    closed_date, sure = None, True
    if status == "Closed":
        closed_date = st.date_input(
            "Closed date *", value=date.today(), max_value=date.today(), format="DD/MM/YYYY",
            key=f"closed_{key}")
        if t["visit_no"] and t["issue_type"] == "Routine":
            st.info(f"Closing also marks {t['amc_code']} visit {t['visit_no']} Completed.")
        sure = st.checkbox(
            "I understand a closed ticket cannot be edited or reopened", key=f"sure_{key}")
    if st.button("Save work", type="primary", key=f"work_{key}"):
        if not sure:
            st.error("Please tick the box to close the ticket.")
            return
        attempt(
            lambda: service_data.save_work(
                t["id"], t["status"], status, staff, technician, planned, resolution, closed_date),
            lambda extra: f"{t['code']} saved. {extra}")


def payment_boxes(t, key):
    options = service_data.PAYMENT_STATUSES
    left, right = st.columns(2)
    payment = left.selectbox(
        "Payment status", options, index=options.index(t["payment_status"] or "Pending"),
        key=f"payment_{key}")
    received = None
    if payment == "Received":
        received = right.date_input(
            "Received date *", max_value=date.today(), format="DD/MM/YYYY", key=f"received_{key}",
            value=date.fromisoformat(t["received_date"]) if t["received_date"] else date.today())
    return payment, received


def parts_table(parts):
    ui.plain_table(
        [{"Part": p["name"], "Quantity": p["quantity"], "Cost per item (₹)": p["cost"],
          "Amount (₹)": round(p["quantity"] * p["cost"], 2)} for p in parts])


def show_money(t, key):
    if t["status"] == "Closed":
        if t["charge"] == "Free":
            st.info("This was a free service.")
            return
        if t["parts"]:
            parts_table(t["parts"])
        st.markdown(f"Service charge: **{rupees(t['service_charge'])}**  |  "
                    f"Total: **{rupees(t['total'])}**")
        payment, received = payment_boxes(t, key)
        if st.button("Save payment", type="primary", key=f"save_payment_{key}"):
            attempt(lambda: service_data.save_payment(t["id"], payment, received),
                    "Payment saved.")
        return
    charges = service_data.CHARGES
    charge = st.radio(
        "Free or Paid", charges, index=charges.index(t["charge"]), horizontal=True,
        key=f"charge_{key}")
    if charge == "Free":
        if st.button("Save money", type="primary", key=f"money_{key}"):
            attempt(lambda: service_data.save_money(t["id"], "Free"), "Saved as a free service.")
        return
    st.markdown("**Parts used** (type in the empty row to add a part)")
    frame = pd.DataFrame(t["parts"], columns=["name", "quantity", "cost"])
    frame = frame.astype({"name": object, "quantity": float, "cost": float})
    edited = st.data_editor(
        frame, num_rows="dynamic", hide_index=True, key=f"parts_{key}",
        column_config={
            "name": st.column_config.TextColumn("Part", width="large"),
            "quantity": st.column_config.NumberColumn("Quantity", min_value=0.0),
            "cost": st.column_config.NumberColumn("Cost per item (₹)", min_value=0.0),
        })
    rows = [{k: (None if pd.isna(v) else v) for k, v in r.items()}
            for r in edited.to_dict("records")]
    service_charge = st.number_input(
        "Service charge (₹)", min_value=0.0, step=100.0, value=float(t["service_charge"]),
        key=f"fee_{key}")
    try:
        total = service_data.total_of(service_data.clean_parts(rows), service_charge)
        st.markdown(f"### Total: {rupees(total)}")
    except ValueError as problem:
        st.caption(f"Total not ready: {problem}")
    payment, received = payment_boxes(t, key)
    if st.button("Save money", type="primary", key=f"money_{key}"):
        attempt(lambda: service_data.save_money(
            t["id"], "Paid", rows, service_charge, payment, received), "Money details saved.")


def show_details(t, key):
    if t["status"] == "Closed":
        st.text(f"Date reported: {ui.day(t['reported_on'])}\nReported by: {t['reported_by']}\n"
                f"Description:\n{t['description']}")
        return
    st.caption("Changing the customer or AMC removes the link to the AMC visit.")
    fields = detail_boxes(f"edit_{key}", t)
    if st.button("Save details", type="primary", key=f"details_{key}"):
        fields.update(technician=t["technician"],
                      planned_date=date.fromisoformat(t["planned_date"])
                      if t["planned_date"] else None)
        attempt(lambda: service_data.update_ticket(t["id"], fields), "Details saved.")


def show_notes(t):
    number = f"{t['id']}_{st.session_state.get('service_form', 0)}"
    note = st.text_area("New note *", key=f"note_{number}")
    staff = staff_box("Staff name *", f"note_staff_{number}")
    if st.button("Add note", type="primary", key=f"add_note_{number}"):
        attempt(lambda: service_data.add_note(t["id"], note, staff), "Note added.")
    st.markdown("**Notes history** (newest first)")
    items = service_data.get_notes(t["id"])
    if not items:
        st.caption("No notes yet.")
    for item in items:
        with st.container(border=True):
            st.text(f"{ui.day(item['created_at'])}  |  {item['staff_name']}")
            st.text(item["note"])
