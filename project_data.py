"""The rules of the project pipeline: stages, payments, costs, notes and handover."""

from datetime import date, datetime, timedelta

import database
import lists
import people
import quotation_data
from database import STAGES

COST_CATEGORIES = ["Material", "Labour", "Transport", "Other"]

# (name, percentage column, the stage at which the money falls due)
MILESTONES = [
    ("Advance", "pay_advance", "Order confirmed"),
    ("On delivery", "pay_delivery", "Material delivered"),
    ("Final (handover)", "pay_commission", "Handover"),
]
HANDOVER = STAGES[-1]


# ---------------------------------------------------------------- reading

def _rows(table, project_id, order="id DESC"):
    # table and order are only ever our own fixed words, never typed by a person
    with database.connect() as conn:
        return [dict(r) for r in conn.execute(
            f"SELECT * FROM {table} WHERE project_id = ? ORDER BY {order}", (project_id,)
        )]


def get_history(project_id):
    return _rows("stage_history", project_id)


def get_payments(project_id):
    return _rows("payments", project_id, "received_date DESC, id DESC")


def get_costs(project_id):
    return _rows("project_costs", project_id, "cost_date DESC, id DESC")


def get_notes(project_id):
    return _rows("project_notes", project_id)


def _due_since(history, trigger):
    """The date the project reached the trigger stage (and has not gone back since)."""
    since = None
    for move in reversed(history):  # oldest first
        if STAGES.index(move["to_stage"]) < STAGES.index(trigger):
            since = None
        elif since is None:
            since = move["moved_on"]
    return since


def received_by_milestone(amounts, payments):
    """(money received, last date) for each milestone. An imported opening balance
    fills the milestones in order, after the payments recorded on each."""
    live = [p for p in payments if not p["cancelled"]]
    opening = [p for p in live if p["opening"]]
    left = sum(p["amount"] for p in opening)
    result = []
    for number, ((name, _, _), amount) in enumerate(zip(MILESTONES, amounts)):
        direct = [p for p in live if p["milestone"] == name and not p["opening"]]
        total = sum(p["amount"] for p in direct)
        share = left if number == len(MILESTONES) - 1 else min(left, max(amount - total, 0))
        left -= share
        dates = [p["received_date"] for p in direct + (opening if share > 0 else [])]
        result.append((round(total + share, 2), max(dates, default=None)))
    return result


def _milestones(project, history, payments, grace, today):
    amounts = quotation_data.payment_amounts(
        project["order_value"], *(project[column] for _, column, _ in MILESTONES)
    )
    result = []
    paid = received_by_milestone(amounts, payments)
    for (name, column, trigger), amount, (total, last_date) in zip(MILESTONES, amounts, paid):
        balance = round(amount - total, 2)
        since = _due_since(history, trigger)
        overdue = bool(
            since and balance > 0 and (today - date.fromisoformat(since)).days > grace
        )
        if amount > 0 and balance <= 0:
            state = "Paid"
        elif amount == 0:
            state = "Nothing to pay"
        elif overdue:
            state = "OVERDUE"
        elif since:
            state = "Due now"
        else:
            state = "Not due yet"
        result.append({
            "name": name, "percent": project[column], "trigger": trigger, "due": amount,
            "received": total, "balance": balance, "due_since": since, "state": state,
            "received_date": last_date,
            "overdue": overdue,
        })
    return result


def all_projects():
    """Every project, with days in stage, payments and warnings worked out."""
    settings = quotation_data.get_settings()
    limit = int(settings["stage_days_limit"])
    grace = int(settings["payment_grace_days"])
    today = date.today()
    projects = database.get_projects()
    for p in projects:
        history = get_history(p["id"])
        payments = get_payments(p["id"])
        p["milestones"] = _milestones(p, history, payments, grace, today)
        p["received"] = round(sum(x["amount"] for x in payments if not x["cancelled"]), 2)
        p["advance_received"] = p["milestones"][0]["received"]
        p["overdue_amount"] = round(
            sum(m["balance"] for m in p["milestones"] if m["overdue"]), 2
        )
        # a finished project stops counting days
        end = date.fromisoformat(p["completed_date"]) if p["completed_date"] else today
        p["days_in_stage"] = (end - date.fromisoformat(p["stage_since"])).days
        p["margin"] = round(p["order_value"] - p["actual_cost"], 2)
        p["warnings"] = []
        if p["overdue_amount"] > 0:
            p["warnings"].append("Payment overdue")
        if p["stage"] != HANDOVER and p["days_in_stage"] > limit:
            p["warnings"].append(f"Over {limit} days in this stage")
    return projects


def get_project(project_id):
    return next((p for p in all_projects() if p["id"] == project_id), None)


def filter_projects(projects, search="", stage="All", handled_by="All", care_of="All",
                    date_from=None, date_to=None):
    """The date range looks at the date the project was created."""
    search = search.strip().lower()
    columns = ["code", "customer", "phone", "site", "care_of", "handled_by", "site_manager",
               "enquiry_code", "quotation_code", "amc_code", "ticket_codes", "old_project_no"]

    def same(value, wanted):
        return wanted == "All" or people.match_key(value) == people.match_key(wanted)

    return [
        p for p in projects
        if (not search or any(search in (p[c] or "").lower() for c in columns))
        and stage in ("All", p["stage"])
        and same(p["handled_by"], handled_by)
        and same(p["care_of"], care_of)
        and (not date_from or p["created_on"] >= date_from.isoformat())
        and (not date_to or p["created_on"] <= date_to.isoformat())
    ]


def summary(projects):
    return {
        "per_stage": {s: sum(p["stage"] == s for p in projects) for s in STAGES},
        "order_value": sum(p["order_value"] for p in projects),
        "advance_received": sum(p["advance_received"] for p in projects),
        "balance": sum(p["balance"] for p in projects),
        "overdue_count": sum(m["overdue"] for p in projects for m in p["milestones"]),
        "overdue_amount": sum(p["overdue_amount"] for p in projects),
    }


# ---------------------------------------------------------------- checking

def _need(value, message):
    value = (value or "").strip()
    if not value:
        raise ValueError(message)
    return value


def _past_date(day, label):
    if not day:
        raise ValueError(f"Please choose the {label}.")
    if day > date.today():
        raise ValueError(f"The {label} cannot be in the future.")
    return day.isoformat()


def _money(amount, label):
    if amount is None or round(amount, 2) <= 0:
        raise ValueError(f"The {label} must be more than 0.")
    return round(float(amount), 2)


def _open(conn, project_id):
    """Take the write lock, then read the project."""
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")
    project = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    if project is None:
        raise ValueError("This project was not found.")
    return project


def _check_movable(project, expected_stage):
    if project["completed_date"] or project["stage"] == HANDOVER:
        raise ValueError(f"{project['code']} is handed over. Its stage is locked.")
    # stops a double click, or two people, from moving it two steps
    if project["stage"] != expected_stage:
        raise ValueError("The stage has already changed. Please look again.")


# ---------------------------------------------------------------- stages

def _move(conn, project, to_stage, staff, reason=None, override=False):
    today = date.today().isoformat()
    conn.execute(
        "UPDATE projects SET stage = ?, stage_since = ? WHERE id = ?",
        (to_stage, today, project["id"]),
    )
    conn.execute(
        """INSERT INTO stage_history
           (project_id, from_stage, to_stage, moved_on, staff_name, reason, override)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (project["id"], project["stage"], to_stage, today, staff, reason, int(override)),
    )


def handover_problem(project):
    """Why the project cannot be handed over normally, or None if it can."""
    if project["order_value"] <= 0:
        return "No order value is entered, so the final payment cannot be checked."
    if project["balance"] > 0.004:
        return f"₹{project['balance']:,.2f} is still to be received."
    return None


def move_forward(project_id, expected_stage, staff, override=False, reason=""):
    """Move one step. Returns the AMC number when this step is the handover."""
    staff = _need(staff, "Please choose your name (staff name).")
    with database.connect() as conn:
        project = _open(conn, project_id)
        _check_movable(project, expected_stage)
        target = STAGES[STAGES.index(project["stage"]) + 1]  # never skips
        if target != HANDOVER:
            _move(conn, project, target, staff)
            return None
        problem = handover_problem(project)
        used_override = False
        if problem:
            if not override:
                raise ValueError(f"Handover is not allowed yet. {problem}")
            reason = _need(reason, "An admin override needs a reason.")
            used_override = True
        _move(conn, project, target, staff, reason if used_override else None, used_override)
        return _complete(conn, project_id)


def move_back(project_id, expected_stage, staff, reason):
    staff = _need(staff, "Please choose your name (staff name).")
    reason = _need(reason, "Please type why the project is moving back.")
    with database.connect() as conn:
        project = _open(conn, project_id)
        _check_movable(project, expected_stage)
        position = STAGES.index(project["stage"])
        if position == 0:
            raise ValueError("This project is already at the first stage.")
        _move(conn, project, STAGES[position - 1], staff, reason)


def _complete(conn, project_id):
    today = date.today()
    conn.execute(
        "UPDATE projects SET completed_date = ? WHERE id = ?", (today.isoformat(), project_id)
    )
    return database.create_amc(conn, project_id, today)


# ---------------------------------------------------------------- payments and costs

def record_payment(project_id, milestone, amount, received_date, staff, remark=""):
    amount = _money(amount, "amount")
    received = _past_date(received_date, "received date")
    staff = _need(staff, "Please choose your name (staff name).")
    with database.connect() as conn:
        project = _open(conn, project_id)
        if project["order_value"] <= 0:
            raise ValueError("Enter the order value first (Details tab).")
        names = [m[0] for m in MILESTONES]
        if milestone not in names:
            raise ValueError("Unknown milestone.")
        amounts = quotation_data.payment_amounts(
            project["order_value"], *(project[column] for _, column, _ in MILESTONES)
        )
        entries = [dict(r) for r in conn.execute(
            "SELECT * FROM payments WHERE project_id = ?", (project_id,))]
        already = received_by_milestone(amounts, entries)[names.index(milestone)][0]
        room = round(min(amounts[names.index(milestone)] - already, project["balance"]), 2)
        if amount > room + 0.004:
            raise ValueError(f"Only ₹{max(room, 0):,.2f} is left to pay on '{milestone}'.")
        conn.execute(
            """INSERT INTO payments
               (project_id, milestone, amount, received_date, staff_name, remark)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (project_id, milestone, amount, received, staff, remark.strip() or None),
        )
        database.refresh_money(conn, project_id)


def add_cost(project_id, cost_date, description, amount, category):
    day = _past_date(cost_date, "cost date")
    description = _need(description, "Please type what the money was spent on.")
    amount = _money(amount, "amount")
    if category not in COST_CATEGORIES:
        raise ValueError("Unknown category.")
    with database.connect() as conn:
        _open(conn, project_id)
        conn.execute(
            """INSERT INTO project_costs (project_id, cost_date, description, amount, category)
               VALUES (?, ?, ?, ?, ?)""",
            (project_id, day, description, amount, category),
        )
        database.refresh_money(conn, project_id)


def _cancel(table, entry_id, staff, reason):
    staff = _need(staff, "Please choose your name (staff name).")
    reason = _need(reason, "Please type why this entry is wrong.")
    with database.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        entry = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (entry_id,)).fetchone()
        if entry is None or entry["cancelled"]:
            raise ValueError("This entry is already cancelled.")
        note = f"{date.today().isoformat()} by {staff}: {reason}"
        conn.execute(f"UPDATE {table} SET cancelled = ? WHERE id = ?", (note, entry_id))
        database.refresh_money(conn, entry["project_id"])


def cancel_payment(payment_id, staff, reason):
    """Wrong entries are crossed out, never erased."""
    _cancel("payments", payment_id, staff, reason)


def cancel_cost(cost_id, staff, reason):
    _cancel("project_costs", cost_id, staff, reason)


# ---------------------------------------------------------------- details and notes

def set_budget(project_id, amount):
    if amount is None or amount < 0:
        raise ValueError("The budget cannot be below 0.")
    with database.connect() as conn:
        _open(conn, project_id)
        conn.execute(
            "UPDATE projects SET budget = ? WHERE id = ?", (round(float(amount), 2), project_id)
        )


def update_details(project_id, care_of, handled_by, site_manager, order_value=None):
    """order_value can only be typed for a project that has no quotation."""
    if care_of == people.ADD_CONTACT:
        raise ValueError("Care of: press 'Save new contact' first, or choose someone.")
    with database.connect() as conn:
        project = _open(conn, project_id)
        conn.execute(
            "UPDATE projects SET care_of = ?, handled_by = ?, site_manager = ? WHERE id = ?",
            (care_of.strip() or None, handled_by.strip() or None,
             site_manager.strip() or None, project_id),
        )
        if order_value is not None and not project["quotation_id"]:
            paid = conn.execute(
                """SELECT coalesce(sum(amount), 0) FROM payments
                   WHERE project_id = ? AND cancelled IS NULL""", (project_id,)
            ).fetchone()[0]
            if order_value < 0 or order_value < paid - 0.004:
                raise ValueError("The order value cannot be less than the money already received.")
            conn.execute(
                "UPDATE projects SET order_value = ? WHERE id = ?",
                (round(float(order_value), 2), project_id),
            )
        database.refresh_money(conn, project_id)


def add_note(project_id, note, staff):
    note = _need(note, "Please type the note.")
    staff = _need(staff, "Please choose your name (staff name).")
    with database.connect() as conn:
        _open(conn, project_id)
        conn.execute(
            """INSERT INTO project_notes (project_id, note, staff_name, created_at)
               VALUES (?, ?, ?, ?)""",
            (project_id, note, staff, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        )


# ---------------------------------------------------------------- practice data

def add_practice_project(days_old=20):
    """A made-up project that started some days ago, so the warnings can be seen."""
    number = len(database.get_enquiries()) + 1
    enquiry_code = database.add_enquiry({
        "customer": f"Practice Customer {number} (Dummy)", "phone": f"90000{number:05d}",
        "site": "Dummy Town", "kw": 3.0, "source": lists.first("source"),
        "handled_by": people.a_staff_name(),
    })
    enquiry = database.get_enquiries(enquiry_code)[0]
    start_day = date.today() - timedelta(days=days_old)
    # the same steps a real customer goes through
    database.update_enquiry_status(enquiry["id"], "Site Visit", site_visit_date=start_day)
    quotation_id, _ = quotation_data.create_quotation(enquiry["id"])
    with database.connect() as conn:
        conn.execute(
            """UPDATE quotations SET package_price = 200000, total = 200000, scope_items = '[]'
               WHERE id = ?""",
            (quotation_id,),
        )
    project_code, _ = quotation_data.confirm_quotation(quotation_id)
    start = start_day.isoformat()
    with database.connect() as conn:
        project_id = conn.execute(
            "SELECT id FROM projects WHERE code = ?", (project_code,)
        ).fetchone()[0]
        conn.execute(
            "UPDATE projects SET created_on = ?, stage_since = ? WHERE id = ?",
            (start, start, project_id),
        )
        conn.execute(
            "UPDATE stage_history SET moved_on = ? WHERE project_id = ?", (start, project_id)
        )
        database.refresh_money(conn, project_id)
    return project_code
