"""The rules of service tickets: creating, working on, charging and closing them."""

from datetime import date, datetime

import database
import lists
import people

STATUSES = ["Open", "In progress", "Closed"]
PRIORITIES = ["Low", "Medium", "High"]
CHARGES = ["Free", "Paid"]
PAYMENT_STATUSES = ["Pending", "Received"]

TICKET_QUERY = """
    SELECT t.*, p.code AS project_code, a.code AS amc_code, v.visit_no
    FROM service_tickets t
    LEFT JOIN projects p ON p.id = t.project_id
    LEFT JOIN amc a ON a.id = t.amc_id
    LEFT JOIN amc_visits v ON v.id = t.visit_id
"""


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _text(value):
    return str(value or "").strip()


# ---------------------------------------------------------------- reading

def overdue_limit():
    with database.connect() as conn:
        return int(database.read_setting(conn, "service_overdue_days"))


def all_tickets():
    """Every ticket, newest first, with its parts and how long it has been open."""
    limit = overdue_limit()
    with database.connect() as conn:
        tickets = [dict(r) for r in conn.execute(TICKET_QUERY + " ORDER BY t.id DESC")]
        parts = [dict(r) for r in conn.execute("SELECT * FROM ticket_parts ORDER BY id")]
    for t in tickets:
        t["parts"] = [p for p in parts if p["ticket_id"] == t["id"]]
        t["total"] = t["cost"] if t["charge"] == "Paid" else 0
        start = date.fromisoformat(t["reported_on"] or t["created_on"][:10])
        end = date.fromisoformat(t["closed_date"]) if t["closed_date"] else date.today()
        t["days_open"] = (end - start).days
        t["overdue"] = t["status"] != "Closed" and t["days_open"] > limit
    return tickets


def summary(tickets):
    month = date.today().isoformat()[:7]
    closed = [t for t in tickets if t["status"] == "Closed"]
    paid = [t for t in tickets if t["charge"] == "Paid"]
    return {
        "open": len(tickets) - len(closed),
        "overdue": sum(t["overdue"] for t in tickets),
        "closed_this_month": sum((t["closed_date"] or "")[:7] == month for t in closed),
        "average_days": sum(t["days_open"] for t in closed) / len(closed) if closed else None,
        "billed": round(sum(t["total"] for t in paid), 2),
        "pending": round(sum(t["total"] for t in paid if t["payment_status"] == "Pending"), 2),
    }


def filter_tickets(tickets, search="", status="All", technician="All", issue_type="All",
                   priority="All", month="All", charge="All"):
    search = _text(search).lower()
    columns = ["code", "customer", "phone", "site", "project_code", "amc_code", "description",
               "technician", "reported_by"]
    return [
        t for t in tickets
        if (status == "All" or t["status"] == status)
        and (technician == "All"
             or people.match_key(t["technician"]) == people.match_key(technician))
        and (issue_type == "All" or t["issue_type"] == issue_type)
        and (priority == "All" or t["priority"] == priority)
        and (month == "All" or (t["reported_on"] or "")[:7] == month)
        and (charge == "All" or t["charge"] == charge)
        and (not search or any(search in str(t[c] or "").lower() for c in columns))
    ]


def get_notes(ticket_id):
    with database.connect() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM ticket_notes WHERE ticket_id = ? ORDER BY id DESC", (ticket_id,))]


def get_history(ticket_id):
    with database.connect() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM ticket_history WHERE ticket_id = ? ORDER BY id DESC", (ticket_id,))]


def get_projects():
    with database.connect() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT id, code, customer, phone, site FROM projects ORDER BY id DESC")]


def get_amcs(project_id):
    with database.connect() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT id, code, status FROM amc WHERE project_id = ? ORDER BY period_no DESC",
            (project_id,))]


def get_visit(visit_id):
    with database.connect() as conn:
        row = conn.execute(
            """SELECT v.*, a.code AS amc_code, a.project_id FROM amc_visits v
               JOIN amc a ON a.id = v.amc_id WHERE v.id = ?""", (visit_id,)).fetchone()
    return dict(row) if row else None


# ---------------------------------------------------------------- create and edit

def _check_details(conn, fields, current_type=None):
    """Check the boxes of a new or edited ticket and return them tidied up."""
    clean = {k: _text(fields.get(k)) for k in
             ["phone", "site", "description", "reported_by", "technician"]}
    reported, planned = fields.get("reported_on"), fields.get("planned_date")
    if not reported:
        raise ValueError("Please choose the date reported.")
    if reported > date.today():
        raise ValueError("The date reported cannot be in the future.")
    if planned and planned < reported:
        raise ValueError("The planned visit date cannot be before the date reported.")
    if fields.get("issue_type") not in lists.options("issue_type", current_type):
        raise ValueError("Please choose the issue type.")
    if fields.get("priority") not in PRIORITIES:
        raise ValueError("Please choose the priority.")
    if not clean["description"]:
        raise ValueError("Please describe the problem.")
    if not clean["reported_by"]:
        raise ValueError("Please choose who reported it.")
    project = conn.execute(
        "SELECT * FROM projects WHERE id = ?", (fields.get("project_id"),)).fetchone()
    if project is None:
        raise ValueError("Please choose the customer (project).")
    amc_id = fields.get("amc_id")
    if amc_id and not conn.execute(
            "SELECT 1 FROM amc WHERE id = ? AND project_id = ?", (amc_id, project["id"])).fetchone():
        raise ValueError("That AMC does not belong to this project.")
    clean.update(
        project_id=project["id"], amc_id=amc_id or None, customer=project["customer"],
        issue_type=fields["issue_type"], priority=fields["priority"],
        reported_on=reported.isoformat(),
        planned_date=planned.isoformat() if planned else None,
        technician=clean["technician"] or None,
    )
    return clean


def create_ticket(fields, visit_id=None):
    """Returns (ticket id, ticket number). Phone and site are copied unless changed."""
    with database.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        clean = _check_details(conn, fields)
        if visit_id:
            visit = conn.execute(
                "SELECT amc_id FROM amc_visits WHERE id = ?", (visit_id,)).fetchone()
            if visit is None or visit["amc_id"] != clean["amc_id"]:
                visit_id = None  # the AMC was changed, so the visit no longer belongs
            else:
                other = conn.execute(
                    "SELECT code FROM service_tickets WHERE visit_id = ? AND status != 'Closed'",
                    (visit_id,)).fetchone()
                if other:
                    raise ValueError(f"This visit already has an open ticket: {other['code']}.")
        clean.update(visit_id=visit_id, status="Open", created_on=_now())
        columns = list(clean)
        cursor = conn.execute(
            f"INSERT INTO service_tickets ({', '.join(columns)}) "
            f"VALUES ({', '.join(':' + c for c in columns)})", clean)
        ticket_id, code = cursor.lastrowid, f"SRV-{cursor.lastrowid:03d}"
        conn.execute("UPDATE service_tickets SET code = ? WHERE id = ?", (code, ticket_id))
        _log(conn, ticket_id, None, "Open", clean["reported_by"])
    return ticket_id, code


def _open_ticket(conn, ticket_id):
    ticket = conn.execute("SELECT * FROM service_tickets WHERE id = ?", (ticket_id,)).fetchone()
    if ticket is None:
        raise ValueError("This ticket was not found.")
    if ticket["status"] == "Closed":
        raise ValueError(f"{ticket['code']} is closed and can no longer be edited.")
    return ticket


def update_ticket(ticket_id, fields):
    with database.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        ticket = _open_ticket(conn, ticket_id)
        clean = _check_details(conn, fields, ticket["issue_type"])
        same_link = (clean["project_id"], clean["amc_id"]) == (ticket["project_id"], ticket["amc_id"])
        clean["visit_id"] = ticket["visit_id"] if same_link else None
        if same_link:
            clean["customer"] = ticket["customer"]
        conn.execute(
            f"UPDATE service_tickets SET {', '.join(f'{c} = :{c}' for c in clean)} "
            "WHERE id = :id", {**clean, "id": ticket_id})


# ---------------------------------------------------------------- work and status

def _log(conn, ticket_id, old, new, staff):
    conn.execute(
        """INSERT INTO ticket_history (ticket_id, changed_at, from_status, to_status, staff_name)
           VALUES (?, ?, ?, ?, ?)""", (ticket_id, _now(), old, new, staff))


def save_work(ticket_id, expected_status, status, staff, technician="", planned_date=None,
              resolution_notes="", closed_date=None):
    """Save the work boxes and move the status. Returns a message about the AMC visit, or ''."""
    staff, technician = _text(staff), _text(technician)
    resolution_notes = _text(resolution_notes)
    if status not in STATUSES:
        raise ValueError("Unknown status.")
    with database.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        ticket = _open_ticket(conn, ticket_id)
        if ticket["status"] != expected_status:
            raise ValueError("The status has changed meanwhile. Please look again.")
        if status != ticket["status"] and not staff:
            raise ValueError("Please choose your name to change the status.")
        if planned_date and planned_date.isoformat() < ticket["reported_on"]:
            raise ValueError("The planned visit date cannot be before the date reported.")
        visit = None
        if status == "Closed":
            if not resolution_notes:
                raise ValueError("Closing needs resolution notes. Please write what was done.")
            if not closed_date:
                raise ValueError("Please choose the closed date.")
            if closed_date > date.today():
                raise ValueError("The closed date cannot be in the future.")
            if closed_date.isoformat() < ticket["reported_on"]:
                raise ValueError("The closed date cannot be before the date reported.")
            if ticket["charge"] == "Paid" and ticket["cost"] <= 0:
                raise ValueError("This paid ticket has no amount yet. Fill the Money tab first.")
            if ticket["visit_id"] and ticket["issue_type"] == "Routine":
                visit = conn.execute(
                    "SELECT * FROM amc_visits WHERE id = ?", (ticket["visit_id"],)).fetchone()
                if visit["status"] != "Completed" and not technician:
                    raise ValueError(
                        "Please choose the technician. It is needed to complete the AMC visit.")
        else:
            closed_date = None
        conn.execute(
            """UPDATE service_tickets SET status = ?, technician = ?, planned_date = ?,
                   resolution_notes = ?, closed_date = ? WHERE id = ?""",
            (status, technician or None, planned_date and planned_date.isoformat(),
             resolution_notes or None, closed_date and closed_date.isoformat(), ticket_id))
        if status != ticket["status"]:
            _log(conn, ticket_id, ticket["status"], status, staff)
        if visit is None:
            return ""
        if visit["status"] == "Completed":
            return f"AMC visit {visit['visit_no']} was already completed, so it was not changed."
        line = f"{ticket['code']}: {resolution_notes}"
        if staff:
            conn.execute("UPDATE amc_visits SET saved_by = ? WHERE id = ?", (staff, visit["id"]))
        report = f"{visit['report_notes']}\n{line}" if visit["report_notes"] else line
        conn.execute(
            """UPDATE amc_visits SET status = 'Completed', completed_date = ?, technician = ?,
                   report_notes = ? WHERE id = ?""",
            (closed_date.isoformat(), technician, report, visit["id"]))
        database.refresh_amc(conn, visit["amc_id"])
        return f"AMC visit {visit['visit_no']} is now marked Completed."


# ---------------------------------------------------------------- money

def clean_parts(rows):
    """Rows from the parts table. Empty rows are ignored."""
    clean = []
    for row in rows:
        name, quantity, cost = _text(row.get("name")), row.get("quantity"), row.get("cost")
        if not name and quantity is None and cost is None:
            continue
        if not name:
            raise ValueError("Every part needs a name.")
        if quantity is None or not quantity > 0:
            raise ValueError(f"Please enter a quantity of more than 0 for '{name}'.")
        if cost is None or not cost >= 0:
            raise ValueError(f"Please enter the cost of '{name}' (0 or more).")
        clean.append({"name": name, "quantity": float(quantity), "cost": round(float(cost), 2)})
    return clean


def total_of(parts, service_charge):
    return round(sum(round(p["quantity"] * p["cost"], 2) for p in parts) + service_charge, 2)


def _check_payment(payment_status, received_date):
    if payment_status not in PAYMENT_STATUSES:
        raise ValueError("Please choose the payment status.")
    if payment_status == "Pending":
        return None
    if not received_date:
        raise ValueError("Please choose the received date.")
    if received_date > date.today():
        raise ValueError("The received date cannot be in the future.")
    return received_date.isoformat()


def save_money(ticket_id, charge, parts=(), service_charge=0, payment_status=None,
               received_date=None):
    """Free or Paid, parts and charge. Only before the ticket is closed."""
    if charge not in CHARGES:
        raise ValueError("Choose Free or Paid.")
    total, received = 0, None
    if charge == "Paid":
        parts = clean_parts(parts)
        service_charge = round(float(service_charge or 0), 2)
        if service_charge < 0:
            raise ValueError("The service charge cannot be negative.")
        total = total_of(parts, service_charge)
        if total <= 0:
            raise ValueError("A paid ticket needs a total of more than 0.")
        received = _check_payment(payment_status, received_date)
    else:
        parts, service_charge, payment_status = [], 0, None
    with database.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        ticket = _open_ticket(conn, ticket_id)
        if ticket["payment_status"] == "Received" and charge == "Free":
            raise ValueError("Money was received for this ticket. Set it back to Pending first.")
        conn.execute("DELETE FROM ticket_parts WHERE ticket_id = ?", (ticket_id,))
        conn.executemany(
            "INSERT INTO ticket_parts (ticket_id, name, quantity, cost) VALUES (?, ?, ?, ?)",
            [(ticket_id, p["name"], p["quantity"], p["cost"]) for p in parts])
        conn.execute(
            """UPDATE service_tickets SET charge = ?, service_charge = ?, cost = ?,
                   payment_status = ?, received_date = ? WHERE id = ?""",
            (charge, service_charge, total, payment_status, received, ticket_id))


def save_payment(ticket_id, payment_status, received_date=None):
    """The one thing that may still change after closing: whether the money arrived."""
    received = _check_payment(payment_status, received_date)
    with database.connect() as conn:
        changed = conn.execute(
            """UPDATE service_tickets SET payment_status = ?, received_date = ?
               WHERE id = ? AND charge = 'Paid'""", (payment_status, received, ticket_id)).rowcount
    if not changed:
        raise ValueError("Only a paid ticket has a payment.")


def add_note(ticket_id, note, staff):
    note, staff = _text(note), _text(staff)
    if not note or not staff:
        raise ValueError("Please type the note and choose your name.")
    with database.connect() as conn:
        conn.execute(
            "INSERT INTO ticket_notes (ticket_id, created_at, staff_name, note) VALUES (?, ?, ?, ?)",
            (ticket_id, _now(), staff, note))
