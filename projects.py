"""The Projects page: summary cards, board, table and one page per project."""

from datetime import date

import streamlit as st

import database
import import_page
import nav
import people
import project_data
import service_data
import service_page
import ui
from database import STAGES
from excel_export import to_excel
from people_widgets import contact_box, filter_box, staff_box


rupees = ui.rupees


def show():
    projects = project_data.all_projects()
    chosen = next((p for p in projects if p["id"] == st.session_state.get("project_page")), None)
    ui.header("Projects", "Confirmed orders on their way to handover.",
              None if chosen else ("📄 Go to quotations", ui.go_to), "projects",
              ("menu", "Quotation"))
    slot = st.empty()
    message = st.session_state.pop("message", None)
    if message:
        slot.success(message)

    if chosen:
        show_project(chosen)
        return

    if not projects:
        st.info("No projects yet. Confirm a quotation, or add an old project below.")
    else:
        show_summary_cards(projects)
        show_banner(projects)
        board_tab, table_tab = st.tabs(["🗂️ Board", "📋 Table"])
        with board_tab:
            show_board(projects)
        with table_tab:
            show_table(projects)
    import_page.show_add_form()
    show_practice()
    nav.settings_links("projects", nav.STAFF, nav.CONTACTS, nav.RULES)


def open_project(project_id):
    st.session_state["project_page"] = project_id


def close_project():
    st.session_state.pop("project_page", None)


def show_summary_cards(projects):
    totals = project_data.summary(projects)
    ui.cards([
        ("Total order value", rupees(totals["order_value"]), f"{len(projects)} project(s)"),
        ("Advance received", rupees(totals["advance_received"]), "Advance milestone", "green"),
        ("Balance due", rupees(totals["balance"]), "Order value minus all money received",
         "red" if totals["balance"] > 0 else None),
        ("Overdue payments", rupees(totals["overdue_amount"]),
         f"{totals['overdue_count']} payment(s) overdue",
         "red" if totals["overdue_count"] else None),
    ])


def show_banner(projects):
    waiting = [p for p in projects if p["warnings"]]
    if waiting:
        ui.banner(
            "projects", f"{len(waiting)} project(s) need attention: stuck or payment overdue.",
            f"Open {waiting[0]['code']}", open_project, (waiting[0]["id"],))


def warning_badges(p):
    return [
        ui.badge("Payment overdue") if w == "Payment overdue"
        else ui.badge("Stuck", label=f"Stuck for {p['days_in_stage']} days", tone="red")
        for w in p["warnings"]
    ]


def imported_badge(p):
    return ui.badge("Imported", tone="blue") if p["batch_id"] else ""


def show_board(projects):
    st.caption("Press a project number to open it. A red badge means it needs attention.")
    with st.container(key="board"):
        for column, stage in zip(st.columns(len(STAGES)), STAGES):
            mine = [p for p in projects if p["stage"] == stage]
            with column:
                ui.show_badges(ui.badge(stage), f"<strong>{len(mine)}</strong>")
                for p in mine:
                    show_card(p)


def show_card(p):
    with st.container(border=True, key=f"panel_project_{p['id']}"):
        st.button(
            f"{p['code']} · {p['kw'] or 0:g} kW", key=f"card_{p['id']}", width="stretch",
            on_click=open_project, args=(p["id"],),
        )
        balance = f"Balance {rupees(p['balance'])}"
        pills = warning_badges(p)
        if p["batch_id"]:
            pills.insert(0, imported_badge(p))
        if not p["quotation_id"]:
            pills.append(ui.badge("No quotation"))
        st.html(
            f'<div class="sf-project"><strong>{ui.esc(p["customer"])}</strong><br>'
            f'<span class="sf-muted">Care of {ui.esc(p["care_of"] or "-")}</span><br>'
            f'<span class="sf-muted">Value {ui.esc(rupees(p["order_value"]))}</span><br>'
            f"{ui.red_if(p['balance'] > 0, balance)}<br>"
            f'{p["days_in_stage"]} day(s) in stage'
            + (f'<br><span class="sf-muted">Old no {ui.esc(p["old_project_no"])}</span>'
               if p["batch_id"] else "") + '</div>'
            f'<div class="sf-row">{"".join(pills)}</div>'
        )


def table_row(p):
    return {
        "Project no.": p["code"],
        "Customer": p["customer"],
        "Site": p["site"] or "",
        "kW": p["kw"],
        "Stage": p["stage"],
        "Days in stage": p["days_in_stage"],
        "Warning": ", ".join(p["warnings"]),
        "Care of": p["care_of"] or "",
        "Handled by": p["handled_by"] or "",
        "Site manager": p["site_manager"] or "",
        "Order value (₹)": p["order_value"],
        "Received (₹)": p["received"],
        "Balance due (₹)": p["balance"],
        "Overdue (₹)": p["overdue_amount"],
        "Budget (₹)": p["budget"],
        "Actual cost (₹)": p["actual_cost"],
        "Margin (₹)": p["margin"],
        "Enquiry no.": p["enquiry_code"] or "",
        "Quotation no.": p["quotation_code"] or "No quotation",
        "AMC no.": p["amc_code"] or "",
        "Service tickets": p["ticket_codes"] or "",
        "Created": p["created_on"],
        "Completed": p["completed_date"] or "",
        "Imported": f"Imported (IMP-{p['batch_id']:03d})" if p["batch_id"] else "",
        "Old project no": p["old_project_no"] or "",
        "System type": p["system_type"] or "",
    }


def show_table(projects):
    counts = project_data.summary(projects)["per_stage"]
    ui.show_badges(*(ui.badge(s, label=f"{s}: {n}") for s, n in counts.items()))
    with st.container(key="filters_projects"):
        search = st.text_input("Search (number, customer, phone, site or staff)", key="p_search")
        first, second, third = st.columns(3)
        stage = first.selectbox("Stage", ["All"] + STAGES, key="p_stage")
        handled_by = filter_box(
            "Handled by", [p["handled_by"] for p in projects], "p_handled", where=second)
        care_of = filter_box(
            "Care of", [p["care_of"] for p in projects], "p_care", kind="contact", where=third)
        left, right = st.columns(2)
        date_from = left.date_input("Created from", value=None, format="DD/MM/YYYY", key="p_from")
        date_to = right.date_input("Created to", value=None, format="DD/MM/YYYY", key="p_to")
    if date_from and date_to and date_from > date_to:
        st.warning("'Created from' is after 'Created to'. Please swap the dates.")
        return

    rows = project_data.filter_projects(
        projects, search, stage, handled_by, care_of, date_from, date_to
    )
    if not rows:
        st.warning("No projects match. Try a different search or filter.")
        return
    table = [table_row(p) for p in rows]
    with ui.download_row():
        st.download_button(
            "⬇️ Download Excel",
            data=to_excel(table, "Projects"),
            file_name=f"projects-{date.today().isoformat()}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            on_click="ignore",
        )

    def cells(p):
        return [
            ui.esc(p["code"]), ui.esc(p["customer"]), ui.esc(f"{p['kw'] or 0:g}"),
            f'<div class="sf-row">{ui.badge(p["stage"])}{imported_badge(p)}</div>',
            ui.esc(p["days_in_stage"]),
            f'<div class="sf-row">{"".join(warning_badges(p))}</div>',
            ui.esc(rupees(p["order_value"])), ui.green(rupees(p["received"])),
            ui.red_if(p["balance"] > 0, rupees(p["balance"])), ui.esc(p["care_of"]),
            ui.esc(p["handled_by"]),
        ]

    ui.pages(
        "projects", rows, "projects",
        ["Project", "Customer", "kW", "Stage", "Days", "Attention", "Order value",
         "Received", "Balance due", "Care of", "Handled by"],
        cells, late=lambda p: p["overdue_amount"] > 0,
        numbers=["Order value", "Received", "Balance due"])
    ui.grid(table, "All columns (sortable table)")
    by_id = {p["id"]: p for p in rows}
    chosen = st.selectbox(
        "Open a project", list(by_id), key="p_open",
        format_func=lambda i: f"{by_id[i]['code']} - {by_id[i]['customer']}",
    )
    st.button("Open", on_click=open_project, args=(chosen,), key="p_open_button")


def show_practice():
    with st.expander("🧪 Practice: add a made-up project that is 20 days old"):
        st.caption(
            "It also adds a dummy enquiry and a confirmed quotation, using your next quotation "
            "and reference numbers. Use it to see the warnings without waiting. "
            "The app has no delete button, so it stays in your lists."
        )
        if st.button("Add practice project"):
            code = project_data.add_practice_project()
            st.session_state["message"] = f"Added practice project {code}."
            st.rerun()


# ------------------------------------------------------------------ one project

def attempt(action, success):
    """Run a save. Show the problem, or show the success message after refreshing."""
    try:
        result = action()
    except ValueError as problem:
        st.error(str(problem))
        return
    number = st.session_state.get("project_form", 0)
    st.session_state["project_form"] = number + 1  # empties the boxes
    st.session_state["message"] = success(result) if callable(success) else success
    st.rerun()


def show_project(p):
    st.button("← Back to all projects", on_click=close_project)
    chips = [
        ui.chip("Enquiry", ui.esc(p["enquiry_code"] or "none")),
        ui.chip("Quotation", ui.esc(p["quotation_code"] or "No quotation")),
        ui.chip("AMC", ui.esc(p["amc_code"] or "not yet")),
        ui.chip("Days in stage", ui.esc(p["days_in_stage"])),
    ]
    if p["batch_id"]:
        chips += [
            ui.chip("Old project no", ui.esc(p["old_project_no"])),
            ui.chip("Batch", ui.esc(f"IMP-{p['batch_id']:03d}")),
            ui.chip("System", ui.esc(p["system_type"])),
            ui.chip("Order date", ui.esc(ui.day(p["created_on"]))),
        ]
    ui.detail_header(
        p["code"], [ui.badge(p["stage"]), imported_badge(p), *warning_badges(p)], p["customer"],
        f"{p['kw'] or 0:g} kW  ·  {p['site'] or 'no site'}", chips)
    tickets = [t for t in service_data.all_tickets() if t["project_id"] == p["id"]]
    st.markdown(f"Service tickets: **{', '.join(t['code'] for t in tickets) or 'none'}**")
    st.button("🛠️ Raise service ticket", key=f"raise_{p['id']}",
              on_click=service_page.raise_ticket, args=(p["id"],))
    if tickets:
        with st.expander(f"Open a service ticket ({len(tickets)})"):
            service_page.ticket_buttons(tickets, "project_ticket")

    ui.cards([
        ("Order value", rupees(p["order_value"]), "Agreed price"),
        ("Total received", rupees(p["received"]), "All payments", "green"),
        ("Balance due", rupees(p["balance"]), "Still to be received",
         "red" if p["balance"] > 0 else None),
        ("Margin", rupees(p["margin"]), "Order value minus actual costs so far"),
    ])

    # the number changes after each save, which gives fresh empty boxes
    n = f"{p['id']}_{st.session_state.get('project_form', 0)}"
    stage_tab, pay_tab, cost_tab, note_tab, detail_tab = st.tabs(
        ["🚦 Stage", "💰 Payments", "🧮 Budget and cost", "📝 Notes", "👤 Details"]
    )
    with stage_tab:
        show_stage(p, n)
    with pay_tab:
        show_payments(p, n)
    with cost_tab:
        show_costs(p, n)
    with note_tab:
        show_notes(p, n)
    with detail_tab:
        show_details(p)


def show_stage(p, n):
    position = STAGES.index(p["stage"])
    st.markdown("  →  ".join(f"**[{s}]**" if s == p["stage"] else s for s in STAGES))

    if p["completed_date"]:
        st.success(
            f"🔒 Handed over on {ui.day(p['completed_date'])}. The stage is locked. "
            f"{p['amc_code']}: {ui.day(p['amc_start'])} to {ui.day(p['amc_end'])}, "
            f"next service due {ui.day(p['amc_next_service']) or 'none'}. See the AMC page."
        )
    else:
        staff = staff_box("Your name (needed for any move) *", f"staff_{n}")
        target = STAGES[position + 1]
        if target == project_data.HANDOVER:
            show_handover(p, n, staff)
        elif st.button(f"Move to next stage: {target} ➡️", type="primary", key=f"next_{n}"):
            attempt(lambda: project_data.move_forward(p["id"], p["stage"], staff),
                    f"{p['code']} moved to {target}.")
        if position > 0:
            with st.expander(f"⬅️ Move back to: {STAGES[position - 1]}"):
                reason = st.text_input("Why is it moving back? *", key=f"why_{n}")
                if st.button("Move back", key=f"back_{n}"):
                    attempt(lambda: project_data.move_back(p["id"], p["stage"], staff, reason),
                            f"{p['code']} moved back to {STAGES[position - 1]}.")

    st.markdown("**Stage history** (newest first)")
    ui.plain_table(
        [
            {
                "Date": h["moved_on"],
                "From": h["from_stage"] or "",
                "To": h["to_stage"],
                "Staff": h["staff_name"],
                "Reason": h["reason"] or "",
                "Admin override": "Yes" if h["override"] else "",
            }
            for h in project_data.get_history(p["id"])
        ]
    )


def show_handover(p, n, staff):
    """Handover finishes the project, so it always asks first."""
    problem = project_data.handover_problem(p)
    override, reason = False, ""
    if problem:
        st.error(f"Handover is blocked. {problem}")
        override = st.checkbox("Admin override: hand over anyway", key=f"override_{n}")
        if not override:
            return
        reason = st.text_input("Reason for the override *", key=f"override_why_{n}")
    key = f"handover_{p['id']}"
    if st.button("Move to next stage: Handover 🏁", type="primary", key=f"next_{n}"):
        st.session_state[key] = True
    if not st.session_state.get(key):
        return
    st.warning(
        f"Hand over **{p['code']}**? The completed date is set to today, the free AMC and its "
        "visit schedule are created, and the stage is locked for good."
    )
    yes_box, no_box, _ = st.columns([1, 1, 3])
    if yes_box.button("Yes, hand over", type="primary", key=f"yes_{n}"):
        def act():
            code = project_data.move_forward(p["id"], p["stage"], staff, override, reason)
            st.session_state.pop(key, None)
            return code

        attempt(act, lambda code: f"{p['code']} is handed over. Created {code}.")
    if no_box.button("Cancel", key=f"no_{n}"):
        st.session_state.pop(key, None)
        st.rerun()


def show_payments(p, n):
    ui.table(
        ["Milestone", "Share %", "Falls due at", "Amount due (₹)", "Received (₹)",
         "Last received on", "Balance (₹)", "State"],
        [
            [
                ui.esc(m["name"]), ui.esc(f"{m['percent']:g}"), ui.esc(m["trigger"]),
                ui.esc(rupees(m["due"])), ui.green(rupees(m["received"])),
                ui.red_if(m["overdue"], ui.day(m["received_date"])),
                ui.red_if(m["balance"] > 0, rupees(m["balance"])), ui.badge(m["state"]),
            ]
            for m in p["milestones"]
        ],
        late=[m["overdue"] for m in p["milestones"]],
        numbers=["Amount due (₹)", "Received (₹)", "Balance (₹)"],
    )
    unpaid = {m["name"]: m for m in p["milestones"] if m["balance"] > 0}
    if p["order_value"] <= 0:
        st.info("This project has no order value yet. Enter it in the Details tab.")
    elif not unpaid or p["balance"] <= 0:
        st.success("Everything is paid.")
    else:
        st.markdown("**Record payment**")
        name = st.selectbox("Milestone", list(unpaid), key=f"milestone_{n}")
        left, right = st.columns(2)
        amount = left.number_input(
            "Amount received (₹) *", min_value=0.0,
            value=float(min(unpaid[name]["balance"], p["balance"])),
            key=f"amount_{n}_{name}",
        )
        received = right.date_input(
            "Received date *", value=date.today(), max_value=date.today(),
            format="DD/MM/YYYY", key=f"received_{n}",
        )
        staff = staff_box("Your name *", f"pay_staff_{n}", where=left)
        remark = right.text_input("Remark (cash, cheque number ...)", key=f"remark_{n}")
        if st.button("Record payment", type="primary", key=f"pay_{n}"):
            attempt(
                lambda: project_data.record_payment(
                    p["id"], name, amount, received, staff, remark),
                f"Payment of {rupees(amount)} recorded for {p['code']}.",
            )
    show_entries(
        project_data.get_payments(p["id"]), n, "payment", project_data.cancel_payment,
        lambda e: {"Date": e["received_date"], "Milestone": e["milestone"],
                   "Amount (₹)": e["amount"], "Staff": e["staff_name"],
                   "Remark": e["remark"] or ""},
    )


def show_entries(entries, n, kind, cancel, row):
    """The list of payments or costs, with a way to cross out a wrong one."""
    if not entries:
        st.caption(f"No {kind}s recorded yet.")
        return
    st.markdown(f"**All {kind} entries**")
    ui.plain_table([{**row(e), "Cancelled": e["cancelled"] or ""} for e in entries])
    live = {e["id"]: row(e) for e in entries if not e["cancelled"]}
    if not live:
        return
    with st.expander(f"Cancel a wrong {kind} entry"):
        chosen = st.selectbox(
            "Which entry?", list(live), key=f"which_{kind}_{n}",
            format_func=lambda i: " | ".join(
                ui.shown(k, v) for k, v in live[i].items() if v != ""),
        )
        staff = staff_box("Your name *", f"cancel_staff_{kind}_{n}")
        reason = st.text_input("Why is it wrong? *", key=f"cancel_why_{kind}_{n}")
        if st.button("Cancel this entry", key=f"cancel_{kind}_{n}"):
            attempt(lambda: cancel(chosen, staff, reason), "Entry cancelled.")


def show_costs(p, n):
    percent = f"{100 * p['margin'] / p['order_value']:.1f}% of order value" if p["order_value"] else ""
    ui.cards([
        ("Budget", rupees(p["budget"]), "Planned cost"),
        ("Actual cost", rupees(p["actual_cost"]), "Recorded so far"),
        ("Margin", rupees(p["margin"]), percent),
    ])
    if p["budget"] > 0:
        left = p["budget"] - p["actual_cost"]
        if left < 0:
            st.error(f"Over budget by {rupees(-left)}.")
        else:
            st.success(f"{rupees(left)} of the budget is left.")
    else:
        st.caption("No budget entered yet.")

    box, button_box = st.columns([2, 1])
    budget = box.number_input(
        "Budget amount (₹)", min_value=0.0, value=float(p["budget"]), step=1000.0,
        key=f"budget_{n}",
    )
    if box.button("Save budget", key=f"save_budget_{n}"):
        attempt(lambda: project_data.set_budget(p["id"], budget), "Budget saved.")
    if p["quoted_price"]:
        if button_box.button(f"Use quoted package price {rupees(p['quoted_price'])}",
                             key=f"quoted_{n}"):
            attempt(lambda: project_data.set_budget(p["id"], p["quoted_price"]),
                    "Budget copied from the quotation.")

    st.markdown("**Add an actual cost**")
    left, right = st.columns(2)
    day = left.date_input("Date *", value=date.today(), max_value=date.today(),
                          format="DD/MM/YYYY", key=f"cost_date_{n}")
    category = right.selectbox("Category", project_data.COST_CATEGORIES, key=f"category_{n}")
    description = left.text_input("Description *", key=f"description_{n}")
    amount = right.number_input("Amount (₹) *", min_value=0.0, step=500.0, key=f"cost_{n}")
    if st.button("Add cost", type="primary", key=f"add_cost_{n}"):
        attempt(lambda: project_data.add_cost(p["id"], day, description, amount, category),
                "Cost added.")
    show_entries(
        project_data.get_costs(p["id"]), n, "cost", project_data.cancel_cost,
        lambda e: {"Date": e["cost_date"], "Description": e["description"],
                   "Category": e["category"], "Amount (₹)": e["amount"]},
    )


def show_notes(p, n):
    note = st.text_area("New note *", key=f"note_{n}")
    staff = staff_box("Staff name *", f"note_staff_{n}")
    if st.button("Add note", type="primary", key=f"add_note_{n}"):
        attempt(lambda: project_data.add_note(p["id"], note, staff), "Note added.")
    notes = project_data.get_notes(p["id"])
    st.markdown("**Notes history** (newest first)")
    if not notes:
        st.caption("No project notes yet.")
    for item in notes:
        with st.container(border=True):
            st.text(f"{ui.day(item['created_at'])}  |  {item['staff_name']}")
            st.text(item["note"])
    if p["enquiry_id"]:
        old = database.get_notes(p["enquiry_id"])
        if old:
            with st.expander(f"Earlier notes from {p['enquiry_code']} ({len(old)})"):
                for item in old:
                    st.text(f"{ui.day(item['created_at'])}  |  {item['staff_name']}\n{item['note']}")


def show_details(p):
    # the key follows the saved values, so the boxes are never out of date
    key = f"{p['id']}_{hash((p['care_of'], p['handled_by'], p['site_manager'], p['order_value']))}"
    with st.container(border=True):
        care_of = contact_box("Care of", f"care_{key}", p["care_of"])
        handled_by = staff_box("Handled by", f"hand_{key}", p["handled_by"])
        manager = staff_box("Site manager", f"mgr_{key}", p["site_manager"])
        order_value = None
        if not p["quotation_id"]:
            order_value = st.number_input(
                "Order value (₹), because this project has no quotation",
                min_value=0.0, value=float(p["order_value"]), step=1000.0, key=f"value_{key}",
            )
        saved = st.button("Save details", type="primary", key=f"save_details_{key}")
    if saved:
        attempt(
            lambda: project_data.update_details(
                p["id"], care_of, handled_by, manager, order_value),
            "Details saved.",
        )
    st.text(f"Phone: {p['phone'] or '-'}\nCreated: {ui.day(p['created_on'])}\n"
            f"Completed: {ui.day(p['completed_date']) or '-'}")
