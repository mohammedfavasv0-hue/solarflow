"""The rules of AMCs: visits, free and paid services, expiry and renewal."""

from datetime import date, timedelta

import database
import people
import project_data
import service_data

VISIT_STATUSES = ["Scheduled", "Completed"]
SKIPPED = "Skipped"  # past visits of an imported project
CHARGES = ["Free", "Paid"]
PAYMENT_STATUSES = ["Pending", "Received"]


# ---------------------------------------------------------------- reading

def get_visits(amc_id):
    with database.connect() as conn:
        visits = [dict(r) for r in conn.execute(
            "SELECT * FROM amc_visits WHERE amc_id = ? ORDER BY visit_no", (amc_id,)
        )]
    today = date.today().isoformat()
    for number, v in enumerate(visits):
        # the due date of the visit that comes after this one
        v["next_due_date"] = visits[number + 1]["due_date"] if number + 1 < len(visits) else None
        v["overdue"] = v["status"] == "Scheduled" and v["due_date"] < today
        # a paid visit is "due now" once the work is done or its date has arrived
        v["payment_due_now"] = (
            v["payment_status"] == "Pending"
            and (v["status"] == "Completed" or v["due_date"] <= today)
        )
    return visits


def totals(visits):
    paid = [v for v in visits if v["charge"] == "Paid"]
    done = [v for v in visits if v["status"] == "Completed"]
    return {
        "free_done": sum(v["charge"] == "Free" for v in done),
        "paid_done": sum(v["charge"] == "Paid" for v in done),
        "billed": round(sum(v["amount"] for v in paid), 2),
        "pending": round(sum(v["amount"] for v in paid if v["payment_status"] == "Pending"), 2),
        "due_now": round(sum(v["amount"] for v in paid if v["payment_due_now"]), 2),
    }


def all_amcs():
    database.expire_amcs()
    with database.connect() as conn:
        amcs = [dict(r) for r in conn.execute(
            """SELECT a.*, p.code AS project_code, p.customer, p.phone, p.site, p.kw,
                      q.code AS quotation_code, e.code AS enquiry_code,
                      (SELECT max(period_no) FROM amc WHERE project_id = a.project_id)
                          AS newest_period
               FROM amc a
               JOIN projects p ON p.id = a.project_id
               LEFT JOIN quotations q ON q.id = a.quotation_id
               LEFT JOIN enquiries e ON e.id = a.enquiry_id
               ORDER BY a.id DESC"""
        )]
    tickets = service_data.all_tickets()
    for a in amcs:
        a["visits"] = get_visits(a["id"])
        a.update(totals(a["visits"]))
        a["tickets"] = [t for t in tickets if t["amc_id"] == a["id"]]
        # paid service tickets of this AMC count in its money too
        for t in a["tickets"]:
            a["billed"] = round(a["billed"] + t["total"], 2)
            if t["payment_status"] == "Pending":
                a["pending"] = round(a["pending"] + t["total"], 2)
                if t["status"] == "Closed":
                    a["due_now"] = round(a["due_now"] + t["total"], 2)
        a["overdue_visits"] = sum(v["overdue"] for v in a["visits"])
        a["can_renew"] = a["status"] == "Expired" and a["period_no"] == a["newest_period"]
    return amcs


def paid_services_due():
    """Every paid visit still waiting for money, oldest due date first."""
    rows = [
        {**v, "amc": a} for a in all_amcs() for v in a["visits"] if v["payment_status"] == "Pending"
    ]
    return sorted(rows, key=lambda r: (r["due_date"], r["id"]))


# ---------------------------------------------------------------- visits

def update_visit(visit_id, status, charge, amount=0, payment_status=None, received_date=None,
                 completed_date=None, technician="", report_notes="", saved_by=""):
    today = date.today()
    technician, report_notes = technician.strip(), report_notes.strip()
    if status not in VISIT_STATUSES + [SKIPPED] or charge not in CHARGES:
        raise ValueError("Unknown status or charge.")
    if status == SKIPPED and charge == "Paid":
        raise ValueError("A skipped visit cannot be charged. Choose Free.")
    if status == "Completed":
        if not completed_date:
            raise ValueError("Please choose the completed date.")
        if completed_date > today:
            raise ValueError("The completed date cannot be in the future.")
        if not technician:
            raise ValueError("Please choose the technician.")
    else:
        completed_date = None
    if charge == "Paid":
        if amount is None or round(amount, 2) <= 0:
            raise ValueError("A paid visit needs an amount of more than 0.")
        if payment_status not in PAYMENT_STATUSES:
            raise ValueError("Please choose the payment status.")
        if payment_status == "Received":
            if not received_date:
                raise ValueError("Please choose the received date.")
            if received_date > today:
                raise ValueError("The received date cannot be in the future.")
        else:
            received_date = None
    else:
        amount, payment_status, received_date = 0, None, None
    with database.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        visit = conn.execute("SELECT * FROM amc_visits WHERE id = ?", (visit_id,)).fetchone()
        if visit is None:
            raise ValueError("This visit was not found.")
        if status == SKIPPED and visit["status"] != SKIPPED:
            raise ValueError("Only an import can mark a visit as Skipped.")
        saved_by = (saved_by or "").strip() or None
        if report_notes != (visit["report_notes"] or "").strip():
            if not saved_by:
                raise ValueError("Please choose your name: it is saved with the report notes.")
        else:
            saved_by = visit["saved_by"]
        # money already received must not disappear by accident
        if visit["payment_status"] == "Received" and charge == "Free":
            raise ValueError("Money was received for this visit. Set it back to Pending first.")
        conn.execute(
            """UPDATE amc_visits SET status = ?, charge = ?, amount = ?, payment_status = ?,
                   received_date = ?, completed_date = ?, technician = ?, report_notes = ?,
                   saved_by = ?
               WHERE id = ?""",
            (status, charge, round(float(amount), 2), payment_status,
             received_date and received_date.isoformat(),
             completed_date and completed_date.isoformat(),
             technician or None, report_notes or None, saved_by, visit_id),
        )
        database.refresh_amc(conn, visit["amc_id"])


# ---------------------------------------------------------------- renewal and missing AMCs

def split_fee(basis, amount, years, count):
    """The amount for each visit. A yearly fee is shared out so the total is exact."""
    if basis == "Per visit":
        return [round(amount, 2)] * count
    total = round(amount * years, 2)
    each = round(total / count, 2)
    return [each] * (count - 1) + [round(total - each * (count - 1), 2)]


def renew(amc_id, start, years, basis, amount):
    """Start a paid period after an expired one. Returns the new AMC number."""
    if basis not in ("Per visit", "Yearly"):
        raise ValueError("Choose 'Per visit' or 'Yearly'.")
    if amount is None or round(amount, 2) <= 0:
        raise ValueError("Please enter the amount.")
    if not isinstance(years, int) or not 1 <= years <= 25:
        raise ValueError("The number of years must be from 1 to 25.")
    if not start:
        raise ValueError("Please choose the start date.")
    database.expire_amcs()
    with database.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        old = conn.execute("SELECT * FROM amc WHERE id = ?", (amc_id,)).fetchone()
        if old is None:
            raise ValueError("This AMC was not found.")
        if old["status"] != "Expired":
            raise ValueError("Only an expired AMC can be renewed.")
        newest = conn.execute(
            "SELECT max(period_no) FROM amc WHERE project_id = ?", (old["project_id"],)
        ).fetchone()[0]
        if old["period_no"] != newest:
            raise ValueError("This AMC has already been renewed.")
        if start.isoformat() < old["end_date"]:
            raise ValueError(f"The new period cannot start before {old['end_date']}.")
        interval = int(database.read_setting(conn, "amc_interval_months"))
        end = database.add_months(start, 12 * years)
        count = len(database.visit_dates(start, end, interval))
        if not count:
            raise ValueError("No visit fits in this period. Check the visit interval in Settings.")
        amounts = split_fee(basis, amount, years, count)
        if min(amounts) <= 0:
            raise ValueError("The amount is too small to share between the visits.")
        return database.insert_amc(
            conn, old["project_id"], start, end, interval, period_no=newest + 1, kind="Paid",
            basis=basis, fee=round(float(amount), 2), amounts=amounts,
        )


def projects_missing_amc():
    with database.connect() as conn:
        return [dict(r) for r in conn.execute(
            """SELECT * FROM projects
               WHERE (stage = 'Handover' OR completed_date IS NOT NULL)
                 AND id NOT IN (SELECT project_id FROM amc)
               ORDER BY id"""
        )]


def create_missing_amcs():
    """Give every handed-over project without an AMC one, starting on its handover date."""
    made = []
    for project in projects_missing_amc():
        with database.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if conn.execute("SELECT 1 FROM amc WHERE project_id = ?", (project["id"],)).fetchone():
                continue
            handover = project["completed_date"] or project["stage_since"] or project["created_on"]
            conn.execute(
                "UPDATE projects SET completed_date = ? WHERE id = ?", (handover, project["id"])
            )
            made.append(database.create_amc(conn, project["id"], date.fromisoformat(handover)))
    return made


# ---------------------------------------------------------------- practice data

def add_practice_expired_amc():
    """A made-up project handed over so long ago that its free AMC has ended."""
    code = project_data.add_practice_project()
    with database.connect() as conn:
        project_id = conn.execute("SELECT id FROM projects WHERE code = ?", (code,)).fetchone()[0]
        years = int(database.read_setting(conn, "amc_free_years"))
    old_day = database.add_months(date.today(), -12 * years) - timedelta(days=30)
    staff = people.a_staff_name()
    for stage in database.STAGES[:5]:
        project_data.move_forward(project_id, stage, staff)
    project_data.move_forward(project_id, database.STAGES[5], staff, True, "Practice data")
    day = old_day.isoformat()
    with database.connect() as conn:
        conn.execute(
            "UPDATE projects SET created_on = ?, stage_since = ?, completed_date = ? WHERE id = ?",
            (day, day, day, project_id),
        )
        conn.execute(
            "UPDATE stage_history SET moved_on = ? WHERE project_id = ?", (day, project_id)
        )
        # replace today's schedule with one that started back then
        amc = conn.execute("SELECT * FROM amc WHERE project_id = ?", (project_id,)).fetchone()
        end = database.add_months(old_day, 12 * years)
        conn.execute("DELETE FROM amc_visits WHERE amc_id = ?", (amc["id"],))
        conn.execute(
            "UPDATE amc SET start_date = ?, end_date = ? WHERE id = ?",
            (day, end.isoformat(), amc["id"]),
        )
        database.add_visits(conn, amc["id"], old_day, end, amc["interval_months"])
    database.expire_amcs()
    return amc["code"]
