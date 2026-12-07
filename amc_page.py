"""The AMC page: the list of AMCs, their visits, paid services and renewal."""

import hashlib
from datetime import date, timedelta

import streamlit as st

import amc_data
import database
import nav
import service_data
import service_page
import ui
from people_widgets import staff_box
from projects import rupees


DUE_TAB = "💰 Paid services due"


def show():
    amcs = amc_data.all_amcs()
    chosen = next((a for a in amcs if a["id"] == st.session_state.get("amc_page")), None)
    ui.header("AMC", "Yearly care of installed systems: visits, payments and renewals.",
              None if chosen else ("📁 Go to projects", ui.go_to), "amc", ("menu", "Projects"))
    slot = st.empty()
    message = st.session_state.pop("message", None)
    if message:
        slot.success(message)

    if chosen:
        show_amc(chosen)
        return

    if amcs:
        show_summary_cards(amcs)
    show_missing()
    if amcs:
        show_banner(amcs)
        list_tab, due_tab = st.tabs(["📋 AMCs", DUE_TAB], key="amc_tab", on_change="rerun")
        with list_tab:
            show_list(amcs)
        with due_tab:
            show_due()
    else:
        st.info("No AMCs yet. One is created when a project is handed over.")
    show_practice()
    nav.settings_links("amc", nav.STAFF, nav.RULES)


def open_amc(amc_id):
    st.session_state["amc_page"] = amc_id


def close_amc():
    st.session_state.pop("amc_page", None)


def attempt(action, success):
    """Run a save. Show the problem, or show the success message after refreshing."""
    try:
        result = action()
    except ValueError as problem:
        st.error(str(problem))
        return
    st.session_state["message"] = success(result) if callable(success) else success
    st.rerun()


# ------------------------------------------------------------------ front page

def show_missing():
    missing = amc_data.projects_missing_amc()
    if missing:
        names = ", ".join(p["code"] for p in missing)
        ui.banner("go_fix_amc", f"Handed-over project(s) without an AMC: {names}",
                  "Create them in Settings → Data fixes", nav.go_to_settings, (nav.FIXES,))


def show_banner(amcs):
    overdue = [a for a in amcs if a["overdue_visits"]]
    due_now = sum(a["due_now"] for a in amcs)
    if overdue:
        visits = sum(a["overdue_visits"] for a in overdue)
        ui.banner("amc", f"{visits} AMC visit(s) are overdue.",
                  f"Open {overdue[0]['code']}", open_amc, (overdue[0]["id"],))
    if due_now:
        ui.banner("amc_money", f"{rupees(due_now)} of AMC and service payments is due now.",
                  "See paid services due", ui.go_to, ("amc_tab", DUE_TAB))


def add_up(amcs, key):
    return round(sum(a[key] for a in amcs), 2)


def show_summary_cards(amcs):
    overdue = sum(a["overdue_visits"] for a in amcs)
    pending = add_up(amcs, "pending")
    expired = sum(a["status"] == "Expired" for a in amcs)
    ui.cards([
        ("Active AMCs", sum(a["status"] == "Active" for a in amcs), f"{expired} Expired"),
        ("Overdue visits", overdue,
         f"Visits done: {int(add_up(amcs, 'free_done'))} free, "
         f"{int(add_up(amcs, 'paid_done'))} paid", "red" if overdue else None),
        ("Amount billed", rupees(add_up(amcs, "billed")),
         "Paid visits and tickets, including future visits"),
        ("Amount pending", rupees(pending), f"{rupees(add_up(amcs, 'due_now'))} due now",
         "red" if pending else None),
    ])


def show_money_cards(a):
    ui.cards([
        ("Free visits done", int(a["free_done"]), "In this AMC"),
        ("Paid visits done", int(a["paid_done"]), "In this AMC"),
        ("Amount billed", rupees(a["billed"]), "Paid visits and tickets"),
        ("Amount pending", rupees(a["pending"]), f"{rupees(a['due_now'])} due now",
         "red" if a["pending"] else None),
    ])


def visit_badge(v):
    if v["overdue"]:
        return ui.badge("Overdue")
    if v["status"] in ("Completed", amc_data.SKIPPED):
        return ui.badge(v["status"])
    soon = (date.today() + timedelta(days=ui.DUE_SOON_DAYS)).isoformat()
    return ui.badge("Due soon" if v["due_date"] <= soon else "Upcoming")


def amc_label(a):
    return f"{a['code']} - {a['customer']} ({a['status']})"


def show_list(amcs):
    with st.container(key="filters_amc"):
        search_box, status_box = st.columns([3, 1])
        search = search_box.text_input(
            "Search (AMC, project, quotation or enquiry number, customer or phone)", key="a_search"
        ).strip().lower()
        status = status_box.selectbox("Status", ["All", "Active", "Expired"], key="a_status")
    columns = ["code", "project_code", "quotation_code", "enquiry_code", "customer", "phone"]
    rows = [
        a for a in amcs
        if (status == "All" or a["status"] == status)
        and (not search or any(search in str(a[c] or "").lower() for c in columns))
    ]
    if not rows:
        st.warning("No AMCs match. Try a different search or status.")
        return
    today = date.today().isoformat()

    def cells(a):
        due = a["next_service_due"]
        return [
            ui.esc(a["code"]), ui.esc(a["project_code"]), ui.esc(a["customer"]),
            ui.esc("Free" if a["kind"] == "Free" else "Paid renewal"), ui.badge(a["status"]),
            ui.esc(f"{ui.day(a['start_date'])} – {ui.day(a['end_date'])}"),
            ui.red_if(due and due < today, ui.day(due)),
            ui.red_if(a["overdue_visits"], a["overdue_visits"]),
            ui.red_if(a["pending"], rupees(a["pending"])),
        ]

    ui.pages("amc", rows, "AMCs",
             ["AMC", "Project", "Customer", "Type", "Status", "Period", "Next visit due",
              "Overdue visits", "Pending"],
             cells, late=lambda a: a["overdue_visits"], numbers=["Overdue visits", "Pending"])
    ui.grid(
        [
            {
                "AMC no.": a["code"],
                "Project no.": a["project_code"],
                "Quotation no.": a["quotation_code"] or "No quotation",
                "Enquiry no.": a["enquiry_code"] or "",
                "Customer": a["customer"],
                "Type": "Free" if a["kind"] == "Free" else "Paid renewal",
                "Status": a["status"],
                "Start": a["start_date"],
                "End": a["end_date"],
                "Next visit due": a["next_service_due"] or "",
                "Overdue visits": a["overdue_visits"],
                "Amount pending (₹)": a["pending"],
                "Service tickets": ", ".join(t["code"] for t in reversed(a["tickets"])),
            }
            for a in rows
        ],
        "All columns (sortable table)",
    )
    by_id = {a["id"]: a for a in rows}
    chosen = st.selectbox(
        "Open an AMC", list(by_id), key="a_open", format_func=lambda i: amc_label(by_id[i])
    )
    st.button("Open", on_click=open_amc, args=(chosen,), key="a_open_button")


def show_due():
    rows = amc_data.paid_services_due()
    show_due_tickets()
    st.markdown("**Paid AMC visits waiting for payment**")
    if not rows:
        st.info("No paid visit is waiting for payment.")
        return
    now = [r for r in rows if r["payment_due_now"]]
    ui.cards([
        ("Due now", rupees(sum(r["amount"] for r in now)), f"{len(now)} visit(s)",
         "red" if now else None),
        ("All pending", rupees(sum(r["amount"] for r in rows)), f"{len(rows)} visit(s)"),
    ])
    only_now = st.checkbox("Show only payments that are due now", key="due_only")
    shown = now if only_now else rows
    st.caption("A payment is 'due now' once the visit is completed or its date has arrived.")

    def cells(r):
        return [
            ui.badge("Due now") if r["payment_due_now"] else ui.badge("Upcoming", label="Later"),
            ui.esc(r["amc"]["code"]), ui.esc(r["amc"]["customer"]), ui.esc(r["amc"]["phone"]),
            ui.esc(r["visit_no"]), ui.red_if(r["overdue"], ui.day(r["due_date"])),
            visit_badge(r), ui.esc(ui.day(r["completed_date"])), ui.esc(rupees(r["amount"])),
        ]

    ui.pages("due", shown, "paid visits",
             ["When", "AMC", "Customer", "Phone", "Visit", "Visit due date", "Visit status",
              "Completed", "Amount"],
             cells, late=lambda r: r["overdue"], numbers=["Amount"])
    by_id = {r["amc"]["id"]: r["amc"] for r in shown}
    if by_id:
        chosen = st.selectbox(
            "Open an AMC to record a payment", list(by_id), key="due_open",
            format_func=lambda i: amc_label(by_id[i]),
        )
        st.button("Open", on_click=open_amc, args=(chosen,), key="due_open_button")


def show_due_tickets():
    tickets = [t for t in service_data.all_tickets() if t["payment_status"] == "Pending"]
    if not tickets:
        return
    st.markdown(
        f"**Paid service tickets waiting for payment** "
        f"({rupees(sum(t['total'] for t in tickets))})")
    service_page.ticket_buttons(tickets, "due_ticket")


def show_practice():
    with st.expander("🧪 Practice: add a made-up AMC that has already expired"):
        st.caption(
            "It adds a dummy enquiry, quotation and project too, handed over just over "
            "5 years ago (or your free period). Use it to try the paid renewal. "
            "The app has no delete button, so they stay in your lists."
        )
        if st.button("Add expired practice AMC"):
            attempt(amc_data.add_practice_expired_amc,
                    lambda code: f"Added expired practice AMC {code}.")


# ------------------------------------------------------------------ one AMC

def show_amc(a):
    st.button("← Back to all AMCs", on_click=close_amc)
    kind = "Free"
    if a["kind"] == "Paid":
        kind = f"Paid renewal, {rupees(a['fee_amount'])} " + (
            "a year" if a["fee_basis"] == "Yearly" else "per visit")
    due = a["next_service_due"]
    soon = (date.today() + timedelta(days=30)).isoformat()
    due_tone = None if not due else "red" if due < date.today().isoformat() else (
        "amber" if due <= soon else "green")
    ui.detail_header(
        a["code"], [ui.badge(a["status"])], a["customer"],
        f"{a['phone'] or 'no phone'}  ·  {a['site'] or 'no site'}",
        [
            ui.chip("Project", ui.esc(a["project_code"])),
            ui.chip("Quotation", ui.esc(a["quotation_code"] or "No quotation")),
            ui.chip("Enquiry", ui.esc(a["enquiry_code"] or "none")),
            ui.chip("Period", ui.esc(a["period_no"])),
            ui.chip("AMC type", ui.esc(kind)),
            ui.chip("From", ui.esc(ui.day(a["start_date"]))),
            ui.chip("To", ui.esc(ui.day(a["end_date"]))),
            ui.chip("Visit every", ui.esc(f"{a['interval_months']} month(s)")),
            ui.chip("Next visit due", ui.esc(ui.day(due) or "none"), due_tone),
        ])
    show_money_cards(a)
    if a["overdue_visits"]:
        st.warning(f"⚠️ {a['overdue_visits']} visit(s) are overdue.")
    if a["status"] == "Expired":
        show_renewal(a)

    codes = ", ".join(t["code"] for t in reversed(a["tickets"]))
    st.markdown(f"Service tickets: **{codes or 'none'}**")
    st.button("🛠️ Raise service ticket", key=f"raise_amc_{a['id']}",
              on_click=service_page.raise_ticket, args=(a["project_id"], a["id"]))
    if a["tickets"]:
        with st.expander(f"Open a service ticket ({len(a['tickets'])})"):
            service_page.ticket_buttons(a["tickets"], "amc_ticket")

    st.markdown(f"**Visit schedule** ({len(a['visits'])} visits)")
    records = [
        {
            "Visit": v["visit_no"],
            "Due date": v["due_date"],
            "Status": "Overdue" if v["overdue"] else v["status"],
            "Free / Paid": v["charge"],
            "Amount (₹)": v["amount"],
            "Payment": v["payment_status"] or "",
            "Received on": v["received_date"] or "",
            "Completed on": v["completed_date"] or "",
            "Technician": v["technician"] or "",
            "Report notes": v["report_notes"] or "",
            "Report saved by": v["saved_by"] or "",
            "Next due date": v["next_due_date"] or "",
            "Service tickets": ", ".join(
                t["code"] for t in reversed(a["tickets"]) if t["visit_id"] == v["id"]),
        }
        for v in a["visits"]
    ]
    columns = ["Visit", "Due date", "Status", "Free / Paid", "Amount", "Payment", "Technician",
               "Action"]
    rows = []
    for v, record in zip(a["visits"], records):
        cells = [
            ui.esc(v["visit_no"]), ui.red_if(v["overdue"], ui.day(v["due_date"])),
            visit_badge(v), ui.esc(v["charge"]), ui.esc(ui.shown("Amount (₹)", v["amount"])),
            ui.badge(v["payment_status"]), ui.esc(v["technician"] or ""), "Details",
        ]
        more = [(c, ui.esc(ui.shown(c, record[c]))) for c in
                ["Received on", "Completed on", "Report notes", "Report saved by",
                 "Next due date", "Service tickets"]]
        rows.append((cells, more, v["overdue"]))
    st.caption("Click a visit to see when it was completed, the report and the payment date.")
    ui.rows_that_open(columns, rows, [0.6, 1.3, 1.3, 0.9, 1.1, 1.1, 1.6, 0.9],
                      numbers=["Amount"])
    ui.grid(records, "Sortable table of the visits")
    if a["visits"]:
        show_visit_form(a)


def show_visit_form(a):
    st.subheader("Update a visit")
    by_id = {v["id"]: v for v in a["visits"]}
    pick = f"pick_{a['id']}"
    if st.session_state.get(pick) not in by_id:
        st.session_state[pick] = next(
            (v["id"] for v in a["visits"] if v["status"] == "Scheduled"), a["visits"][0]["id"])
    visit_id = st.selectbox(
        "Which visit?", list(by_id), key=pick,
        format_func=lambda i: f"Visit {by_id[i]['visit_no']} - due {ui.day(by_id[i]['due_date'])}",
    )
    v = by_id[visit_id]
    waiting = next(
        (t for t in a["tickets"] if t["visit_id"] == v["id"] and t["status"] != "Closed"), None)
    if waiting:
        st.button(f"Open {waiting['code']} (ticket for this visit)", key=f"open_visit_{v['id']}",
                  on_click=service_page.open_ticket, args=(waiting["id"],))
    else:
        st.button("🛠️ Raise service ticket for this visit", key=f"raise_visit_{v['id']}",
                  on_click=service_page.raise_ticket, args=(a["project_id"], a["id"], v["id"]))
    # the key follows the saved values, so the boxes are never out of date
    key = f"{v['id']}_{hashlib.md5(repr(sorted(v.items())).encode()).hexdigest()[:8]}"
    left, right = st.columns(2)
    statuses = amc_data.VISIT_STATUSES + (
        [amc_data.SKIPPED] if v["status"] == amc_data.SKIPPED else [])
    status = left.selectbox(
        "Status", statuses, index=statuses.index(v["status"]), key=f"status_{key}")
    charge = right.selectbox(
        "Free or Paid", amc_data.CHARGES,
        index=amc_data.CHARGES.index(v["charge"]), key=f"charge_{key}")
    completed = None
    if status == "Completed":
        completed = left.date_input(
            "Completed date *", max_value=date.today(), format="DD/MM/YYYY", key=f"done_{key}",
            value=date.fromisoformat(v["completed_date"]) if v["completed_date"] else date.today())
    technician = staff_box(
        "Technician" + (" *" if status == "Completed" else ""), f"tech_{key}",
        v["technician"], technicians=True, where=right)
    amount, payment, received = 0, None, None
    if charge == "Paid":
        first, second = st.columns(2)
        amount = first.number_input(
            "Amount (₹) *", min_value=0.0, step=100.0, value=float(v["amount"]),
            key=f"amount_{key}")
        payment = second.selectbox(
            "Payment status", amc_data.PAYMENT_STATUSES,
            index=amc_data.PAYMENT_STATUSES.index(v["payment_status"] or "Pending"),
            key=f"payment_{key}")
        if payment == "Received":
            received = second.date_input(
                "Received date *", max_value=date.today(), format="DD/MM/YYYY",
                key=f"received_{key}",
                value=date.fromisoformat(v["received_date"]) if v["received_date"]
                else date.today())
    notes = st.text_area("Report notes", value=v["report_notes"] or "", key=f"notes_{key}")
    saved_by = staff_box("Your name (saved with new or changed report notes)", f"saver_{key}")
    if st.button("Save visit", type="primary", key=f"save_{key}"):
        attempt(
            lambda: amc_data.update_visit(
                v["id"], status, charge, amount, payment, received, completed, technician, notes,
                saved_by),
            f"Visit {v['visit_no']} of {a['code']} saved.",
        )


def show_renewal(a):
    if not a["can_renew"]:
        st.info("This period has ended and a newer AMC period exists for the project.")
        return
    st.error(f"This AMC ended on {ui.day(a['end_date'])}.")
    with st.expander("🔁 Start paid renewal"):
        old_end = date.fromisoformat(a["end_date"])
        left, right = st.columns(2)
        start = left.date_input(
            "New start date", value=max(date.today(), old_end), min_value=old_end,
            format="DD/MM/YYYY", key=f"renew_start_{a['id']}")
        years = right.number_input(
            "Number of years", min_value=1, max_value=25, value=1, key=f"renew_years_{a['id']}")
        basis = left.selectbox("The amount is", ["Yearly", "Per visit"], key=f"basis_{a['id']}")
        amount = right.number_input(
            "Amount (₹) *", min_value=0.0, step=500.0, key=f"fee_{a['id']}")
        with database.connect() as conn:
            interval = int(database.read_setting(conn, "amc_interval_months"))
        if start:
            end = database.add_months(start, 12 * int(years))
            count = len(database.visit_dates(start, end, interval))
            if count and amount > 0:
                parts = amc_data.split_fee(basis, amount, int(years), count)
                st.info(
                    f"This makes {count} paid visits (one every {interval} month(s)) until "
                    f"{ui.day(end)}, about {rupees(parts[0])} each, "
                    f"{rupees(round(sum(parts), 2))} in total."
                )
        sure = st.checkbox("I have checked the amount", key=f"sure_renew_{a['id']}")
        if st.button("Start paid renewal", type="primary", key=f"renew_{a['id']}"):
            if not sure:
                st.error("Please tick 'I have checked the amount' first.")
                return

            def act():
                code = amc_data.renew(a["id"], start, int(years), basis, amount)
                new = next(x for x in amc_data.all_amcs() if x["code"] == code)
                st.session_state["amc_page"] = new["id"]
                return code

            attempt(act, lambda code: f"Created paid renewal {code}.")
