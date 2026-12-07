"""Bringing old projects into SolarFlow: the Excel layout, the checks, saving and undo."""

import json
import re
from datetime import date, datetime
from io import BytesIO

from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

import database
import lists
import people
from database import STAGES

HANDOVER = STAGES[-1]
OPENING = "Opening balance (imported)"
BY_HAND = "Added by hand"
MAX_ROWS = 5000
VISIT_CHOICES = {
    "completed": "Mark visits before today as Completed (imported)",
    "overdue": "Leave as Overdue",
    "skipped": "Mark as Skipped",
}

# THE EXCEL LAYOUT. This is the only place that says what the columns are called.
# (key, heading, must be filled, column width, instruction, other headings accepted)
COLUMNS = [
    ("old_no", "Old project no", True, 18, "Your old number. It must be different on every row.",
     ["old project number", "old no", "project no", "project number"]),
    ("customer", "Customer name", True, 28, "Name of the customer.", ["customer"]),
    ("phone", "Phone", False, 16, "10 digits. A missing phone gives a warning only.",
     ["phone number", "mobile", "mobile no", "contact number"]),
    ("site", "Site", False, 22, "Site or location.", ["site / location", "location", "site location"]),
    ("kw", "kW", True, 8, "System size, a number above 0.",
     ["system size", "system size kw", "capacity", "capacity kw"]),
    ("system_type", "System type", True, 16, "Choose from the dropdown.", ["type"]),
    ("stage", "Stage", True, 22, "Choose from the dropdown.", ["project stage", "current stage"]),
    ("order_date", "Order date", True, 14, "Day/month/year. Not in the future.", ["order confirmed date"]),
    ("handover_date", "Handover date", False, 16, "Needed when the stage is Handover.",
     ["handed over date", "date of handover"]),
    ("order_value", "Order value", True, 16, "Amount in rupees, numbers only.",
     ["order amount", "project value"]),
    ("received", "Amount received", False, 18, "Total money received so far. Empty means 0.",
     ["received", "received amount", "amount paid"]),
    ("care_of", "Care of", False, 22, "Person in charge of the project.", []),
    ("handled_by", "Handled by", False, 24, "Choose from the Staff dropdown, or leave empty.", []),
    ("notes", "Notes", False, 40, "Anything worth keeping.", ["note", "remarks", "remark"]),
]
HEADINGS = {c[0]: c[1] for c in COLUMNS}


# ---------------------------------------------------------------- small helpers

def _text(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)  # Excel gives 9000000001.0 for a typed number
    return " ".join(str(value).split())


def old_key(value):
    return "".join(_text(value).split()).lower()


def _heading_key(value):
    """'Order value (₹) *' and 'order value' count as the same heading."""
    text = re.sub(r"\(.*?\)", " ", str(value or "").lower())
    return "".join(ch for ch in text if ch.isalnum())


KNOWN = {_heading_key(name): c[0] for c in COLUMNS for name in [c[1], *c[5]]}


def _number(value):
    """A number, or None if it is not one. Accepts 1,60,000 and ₹ 160000."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if abs(value) < 1e12 else None
    text = re.sub(r"(?i)rs\.?|₹|,|\s", "", str(value))
    return float(text) if re.fullmatch(r"-?\d{1,12}(\.\d+)?", text) else None


def _date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = _text(value)
    for shape in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d %b %Y", "%d-%b-%Y"):
        try:
            found = datetime.strptime(text, shape).date()
        except ValueError:
            continue
        return found if found.year >= 1990 else None
    return None


# ---------------------------------------------------------------- reading the file

def read_file(data):
    """The filled rows of an .xlsx file: [{'row': Excel row number, 'values': {...}}]."""
    try:
        book = load_workbook(BytesIO(data), read_only=True, data_only=True)
    except Exception as problem:  # a damaged file, or not really an Excel file
        raise ValueError("This file cannot be read. Please upload an .xlsx Excel file.") from problem
    try:
        best = None
        for sheet in book.worksheets:
            for number, line in enumerate(sheet.iter_rows(max_row=15, values_only=True), start=1):
                found = {}
                for position, cell in enumerate(line):
                    key = KNOWN.get(_heading_key(cell))
                    if key and key not in found:
                        found[key] = position
                if best is None or len(found) > len(best[2]):
                    best = (sheet, number, found)
        if best is None or len(best[2]) < 4:
            raise ValueError(
                "No heading row was found. Use the headings of the blank template: "
                + ", ".join(HEADINGS.values()) + ".")
        sheet, heading_row, found = best
        missing = [c[1] for c in COLUMNS if c[2] and c[0] not in found]
        if missing:
            raise ValueError(
                f"Sheet '{sheet.title}' has no column called: {', '.join(missing)}. "
                "Compare your headings with the blank template.")
        rows = []
        lines = sheet.iter_rows(min_row=heading_row + 1, values_only=True)
        for number, line in enumerate(lines, start=heading_row + 1):
            values = {key: (line[at] if at < len(line) else None) for key, at in found.items()}
            if any(_text(v) for v in values.values()):
                rows.append({"row": number, "values": values})
                if len(rows) > MAX_ROWS:
                    raise ValueError(f"The file has more than {MAX_ROWS} rows. Please split it.")
    finally:
        book.close()
    if not rows:
        raise ValueError("The file has headings but no rows to import.")
    return rows


# ---------------------------------------------------------------- checking

def _known_data(conn):
    projects = conn.execute(
        "SELECT code, phone, site, old_project_no, old_project_key FROM projects").fetchall()
    places = {}
    for p in projects:
        phone, site = database.phone_key(p["phone"] or ""), _text(p["site"]).lower()
        if phone and site:
            places.setdefault((phone, site), p["code"])
    values = {
        name: {lists.key(r["name"]): r["name"] for r in conn.execute(
            "SELECT name FROM list_values WHERE list = ? AND status = 'Active'", (name,))}
        for name in ["system_type"]
    }
    staff = [dict(r) for r in conn.execute("SELECT name, status FROM staff")]
    old = {p["old_project_key"]: p["code"] for p in projects if p["old_project_key"]}
    return old, places, values["system_type"], staff


def _check_row(values, system_types, staff):
    """Returns (clean values, errors, warnings) for one row."""
    errors, warnings = [], []
    clean = {k: _text(values.get(k)) for k in
             ["old_no", "customer", "phone", "site", "care_of", "handled_by"]}
    clean["notes"] = str(values.get("notes") or "").strip()
    for key, heading, required, *_ in COLUMNS:
        if required and not _text(values.get(key)):
            errors.append(f"{heading} is missing")

    for key, name in [("kw", "kW"), ("order_value", "Order value"), ("received", "Amount received")]:
        raw, clean[key] = values.get(key), None
        if not _text(raw):
            continue
        number = _number(raw)
        if number is None:
            errors.append(f"{name} is not a number: '{_text(raw)}'")
        elif number < 0 or (number == 0 and key != "received"):
            errors.append(f"{name} must be more than 0" if key != "received"
                          else "Amount received cannot be below 0")
        else:
            clean[key] = round(number, 2)
    if not _text(values.get("received")):
        clean["received"] = 0.0
    if (clean["received"] is not None and clean["order_value"] is not None
            and clean["received"] > clean["order_value"] + 0.004):
        errors.append("Amount received is greater than the order value")

    clean["system_type"] = clean["stage"] = ""
    typed = _text(values.get("system_type"))
    if typed:
        clean["system_type"] = system_types.get(lists.key(typed), "")
        if not clean["system_type"]:
            errors.append(f"System type '{typed}' is not in the allowed list "
                          f"({', '.join(system_types.values())})")
    typed = _text(values.get("stage"))
    if typed:
        clean["stage"] = next((s for s in STAGES if s.lower() == typed.lower()), "")
        if not clean["stage"]:
            errors.append(f"Stage '{typed}' is not in the allowed list ({', '.join(STAGES)})")

    for key, name in [("order_date", "Order date"), ("handover_date", "Handover date")]:
        raw, clean[key] = values.get(key), None
        if not _text(raw):
            continue
        found = _date(raw)
        if found is None:
            errors.append(f"{name} is not a date I can read: '{_text(raw)}' (use day/month/year)")
        elif found > date.today():
            errors.append(f"{name} is in the future")
        else:
            clean[key] = found
    if clean["stage"] == HANDOVER:
        if not _text(values.get("handover_date")):
            errors.append("Stage is Handover but there is no handover date")
        if (clean["order_date"] and clean["handover_date"]
                and clean["handover_date"] < clean["order_date"]):
            errors.append("Handover date is before the order date")
    elif _text(values.get("handover_date")):
        warnings.append("Handover date is ignored because the stage is not Handover")
        clean["handover_date"] = None

    if clean["handled_by"]:
        person = people.find(staff, clean["handled_by"])
        if person is None:
            errors.append(f"Handled by '{clean['handled_by']}' is not in the Staff list "
                          "(add the person in Settings → Staff)")
        else:
            clean["handled_by"] = person["name"]
    if clean["care_of"] == people.ADD_CONTACT:
        errors.append("Care of: choose a contact, or save the new one first")
    if not clean["phone"]:
        warnings.append("Phone is missing")
    elif len(database.phone_key(clean["phone"])) < 10:
        warnings.append("Phone has fewer than 10 digits")
    return clean, errors, warnings


def check(rows, conn=None):
    """Check every row. Nothing is saved."""
    if conn is None:
        with database.connect() as conn:
            return check(rows, conn)
    old, places, system_types, staff = _known_data(conn)
    seen_old, seen_places, results = {}, {}, []
    for item in rows:
        clean, errors, warnings = _check_row(item["values"], system_types, staff)
        duplicate = None
        key = old_key(clean["old_no"])
        if key in old:
            duplicate = f"Old project no '{clean['old_no']}' already exists as {old[key]}"
        elif key and key in seen_old:
            duplicate = f"Old project no '{clean['old_no']}' is also on row {seen_old[key]}"
        place = (database.phone_key(clean["phone"]), clean["site"].lower())
        if all(place) and not duplicate:
            if place in places:
                warnings.append(f"Same phone and site already exist on {places[place]}")
            elif place in seen_places:
                warnings.append(f"Same phone and site as row {seen_places[place]}")
        if not errors and not duplicate:
            seen_old[key] = item["row"]
            if all(place):
                seen_places.setdefault(place, item["row"])
        results.append({**item, "clean": clean, "errors": errors, "warnings": warnings,
                        "duplicate": duplicate})
    return results


def valid(results):
    return [r for r in results if not r["errors"] and not r["duplicate"]]


def counts(results):
    good = valid(results)
    return {
        "total": len(results),
        "ok": len(good),
        "errors": sum(bool(r["errors"]) and not r["duplicate"] for r in results),
        "duplicates": sum(bool(r["duplicate"]) for r in results),
        "warnings": sum(bool(r["warnings"]) for r in good),
        "handover": sum(r["clean"]["stage"] == HANDOVER for r in good),
    }


def problems(results):
    """One line for each thing to tell the user about."""
    lines = []
    for r in results:
        base = {"row": r["row"], "old_no": r["clean"]["old_no"], "customer": r["clean"]["customer"]}
        if r["duplicate"]:
            lines.append({**base, "kind": "Skipped", "reason": r["duplicate"] + ", so it is skipped"})
            continue
        for reason in r["errors"]:
            lines.append({**base, "kind": "Error", "reason": reason})
        for reason in r["warnings"]:
            lines.append({**base, "kind": "Warning", "reason": reason})
    return [{"id": n, **line} for n, line in enumerate(lines)]


# ---------------------------------------------------------------- saving

def _save_project(conn, batch_id, clean, visit_choice):
    today = date.today()
    handover = clean["handover_date"] if clean["stage"] == HANDOVER else None
    # days in stage count from today, except for projects already handed over
    since = (handover or today).isoformat()
    ordered = clean["order_date"].isoformat()
    cursor = conn.execute(
        """INSERT INTO projects (quotation_id, enquiry_id, batch_id, old_project_no, old_project_key,
               customer, phone, site, kw, system_type, care_of, handled_by, order_value, created_on,
               stage, stage_since, completed_date)
           VALUES (NULL, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (batch_id, clean["old_no"], old_key(clean["old_no"]), clean["customer"], clean["phone"],
         clean["site"] or None, clean["kw"], clean["system_type"], clean["care_of"] or None,
         clean["handled_by"] or None, clean["order_value"], ordered, clean["stage"], since,
         handover and handover.isoformat()),
    )
    project_id = cursor.lastrowid
    conn.execute("UPDATE projects SET code = ? WHERE id = ?", (f"PRJ-{project_id:03d}", project_id))
    conn.execute(
        """INSERT INTO stage_history (project_id, to_stage, moved_on, staff_name, reason)
           VALUES (?, ?, ?, 'System', ?)""",
        (project_id, clean["stage"], since, f"Imported (IMP-{batch_id:03d})"))
    if clean["received"] > 0:
        conn.execute(
            """INSERT INTO payments
                   (project_id, milestone, amount, received_date, staff_name, opening)
               VALUES (?, ?, ?, ?, 'System', 1)""",
            (project_id, OPENING, clean["received"], ordered))
    database.set_payment_split(conn, project_id)  # the split from Settings; also the totals
    if clean["notes"]:
        conn.execute(
            """INSERT INTO project_notes (project_id, note, staff_name, created_at)
               VALUES (?, ?, 'System', ?)""",
            (project_id, clean["notes"], datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
    if handover:
        database.create_amc(conn, project_id, handover)
        _past_visits(conn, project_id, visit_choice)
    conn.execute("UPDATE projects SET import_snapshot = ? WHERE id = ?",
                 (json.dumps(_snapshot(conn, project_id)), project_id))


def _past_visits(conn, project_id, choice):
    amc = conn.execute("SELECT id FROM amc WHERE project_id = ?", (project_id,)).fetchone()
    today = date.today().isoformat()
    if choice == "completed":
        conn.execute(
            """UPDATE amc_visits SET status = 'Completed', completed_date = due_date,
                   report_notes = 'Completed (imported)'
               WHERE amc_id = ? AND due_date < ?""", (amc["id"], today))
    elif choice == "skipped":
        conn.execute(
            """UPDATE amc_visits SET status = 'Skipped', report_notes = 'Skipped (imported)'
               WHERE amc_id = ? AND due_date < ?""", (amc["id"], today))
    database.refresh_amc(conn, amc["id"])


def run_import(rows, file_name, visit_choice="completed"):
    """Save the valid rows as one batch. Returns (batch number, the checked rows)."""
    if visit_choice not in VISIT_CHOICES:
        raise ValueError("Please choose what to do with past AMC visits.")
    with database.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        results = check(rows, conn)  # checked again now, so nothing can slip in between
        good, number = valid(results), counts(results)
        if not good:
            raise ValueError("There is no valid row to import.")
        batch_id = conn.execute(
            """INSERT INTO import_batches (file_name, imported_at, rows_total, rows_imported,
                   rows_error, rows_duplicate, rows_warning, visit_choice)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (file_name, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), number["total"],
             number["ok"], number["errors"], number["duplicates"], number["warnings"],
             visit_choice)).lastrowid
        for r in good:
            _save_project(conn, batch_id, r["clean"], visit_choice)
    return f"IMP-{batch_id:03d}", results


def add_one(values, visit_choice="completed"):
    """The 'Add old project' form: the same checks, saved as a batch of one."""
    return run_import([{"row": 1, "values": values}], BY_HAND, visit_choice)


def project_of(old_no):
    with database.connect() as conn:
        row = conn.execute(
            "SELECT code FROM projects WHERE old_project_key = ?", (old_key(old_no),)).fetchone()
    return row["code"] if row else ""


# ---------------------------------------------------------------- history and undo

def history():
    with database.connect() as conn:
        batches = [dict(r) for r in conn.execute("SELECT * FROM import_batches ORDER BY id DESC")]
    for b in batches:
        b["code"] = f"IMP-{b['id']:03d}"
    return batches


# what is compared, to notice work done after the import
WATCHED = {
    "project details": """SELECT stage, stage_since, completed_date, order_value, budget,
                                 site_manager
                          FROM projects WHERE id = ?""",
    "payments": "SELECT id, amount, cancelled FROM payments WHERE project_id = ? ORDER BY id",
    "costs": "SELECT id, amount, cancelled FROM project_costs WHERE project_id = ? ORDER BY id",
    "notes": "SELECT id FROM project_notes WHERE project_id = ? ORDER BY id",
    "service tickets": "SELECT id FROM service_tickets WHERE project_id = ? ORDER BY id",
    "AMC renewal": "SELECT id FROM amc WHERE project_id = ? ORDER BY id",
    "AMC visits": """SELECT v.id, v.status, v.charge, v.amount, v.payment_status, v.completed_date,
                            v.report_notes
                     FROM amc_visits v JOIN amc a ON a.id = v.amc_id
                     WHERE a.project_id = ? ORDER BY v.id""",
}


def _snapshot(conn, project_id):
    return {name: [list(r) for r in conn.execute(sql, (project_id,))]
            for name, sql in WATCHED.items()}


def _changed(conn, batch_id):
    """Projects of this batch that have been worked on since: [(code, what changed)]."""
    found = []
    for p in conn.execute(
            "SELECT id, code, import_snapshot FROM projects WHERE batch_id = ? ORDER BY id",
            (batch_id,)).fetchall():
        before = json.loads(p["import_snapshot"] or "{}")
        now = json.loads(json.dumps(_snapshot(conn, p["id"])))
        what = [name for name in WATCHED if before.get(name) != now[name]]
        if what:
            found.append((p["code"], ", ".join(what)))
    return found


def batch_projects(batch_id):
    with database.connect() as conn:
        return [r["code"] for r in conn.execute(
            "SELECT code FROM projects WHERE batch_id = ? ORDER BY id", (batch_id,))]


def undo(batch_id):
    """Remove everything the batch created. Refused if any of it has been worked on since."""
    with database.connect() as conn:
        batch = conn.execute("SELECT * FROM import_batches WHERE id = ?", (batch_id,)).fetchone()
        if batch is None or batch["undone_at"]:
            raise ValueError("This import was not found, or it is already undone.")
        database.backup_before(conn, f"undo-IMP-{batch_id:03d}")
        conn.execute("BEGIN IMMEDIATE")
        changed = _changed(conn, batch_id)
        if changed:
            listed = "; ".join(f"{code} ({what})" for code, what in changed[:20])
            more = f" and {len(changed) - 20} more" if len(changed) > 20 else ""
            raise ValueError(
                f"Nothing was removed. {len(changed)} project(s) were worked on after the "
                f"import: {listed}{more}.")
        mine = "SELECT id FROM projects WHERE batch_id = ?"
        conn.execute(
            f"""DELETE FROM amc_visits WHERE amc_id IN
                (SELECT id FROM amc WHERE project_id IN ({mine}))""", (batch_id,))
        for table in ["amc", "payments", "project_costs", "project_notes", "stage_history"]:
            conn.execute(f"DELETE FROM {table} WHERE project_id IN ({mine})", (batch_id,))
        removed = conn.execute("DELETE FROM projects WHERE batch_id = ?", (batch_id,)).rowcount
        conn.execute(
            "UPDATE import_batches SET undone_at = ? WHERE id = ?",
            (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), batch_id))
    return removed


# ---------------------------------------------------------------- Excel files

def template(error_rows=None):
    """The blank template. With 'error_rows' it holds those rows and what to fix on each."""
    book = Workbook()
    sheet = book.active
    sheet.title = "Projects"
    extra = ["Row in your file", "What to fix"] if error_rows is not None else []
    sheet.append([f"{c[1]} *" if c[2] else c[1] for c in COLUMNS] + extra)
    for r in error_rows or []:
        reasons = r["errors"] + ([r["duplicate"]] if r["duplicate"] else [])
        sheet.append([_cell(r["values"].get(c[0])) for c in COLUMNS]
                     + [r["row"], "; ".join(reasons)])
    for line in sheet.iter_rows(min_row=2):
        for cell in line:
            if isinstance(cell.value, str):
                cell.data_type = "s"  # typed text must never become a formula
    widths = [c[3] for c in COLUMNS] + [16, 70][:len(extra)]
    for number, width in enumerate(widths, start=1):
        letter = get_column_letter(number)
        sheet.column_dimensions[letter].width = width
        head = sheet.cell(1, number)
        head.font = Font(bold=True)
        head.fill = PatternFill("solid", start_color="DDEBDD")
        head.alignment = Alignment(vertical="center", wrap_text=True)
    sheet.freeze_panes = "A2"
    last = max(1000, sheet.max_row)
    keys = [c[0] for c in COLUMNS]
    for key in ["order_date", "handover_date"]:
        for row in range(2, last + 1):
            sheet.cell(row, keys.index(key) + 1).number_format = "DD/MM/YYYY"

    choices = book.create_sheet("Lists")
    columns = {
        "system_type": lists.active("system_type"),
        "stage": list(STAGES),
        "handled_by": people.active_names(),
    }
    for number, (key, values) in enumerate(columns.items(), start=1):
        letter = get_column_letter(number)
        choices.cell(1, number, HEADINGS[key]).font = Font(bold=True)
        choices.column_dimensions[letter].width = 28
        for row, value in enumerate(values, start=2):
            choices.cell(row, number, value).data_type = "s"
        if values:
            rule = DataValidation(
                type="list", formula1=f"Lists!${letter}$2:${letter}${len(values) + 1}",
                allow_blank=True, showErrorMessage=True, errorTitle="Not in the list",
                error="Please choose from the dropdown.")
            target = get_column_letter(keys.index(key) + 1)
            rule.add(f"{target}2:{target}{last}")
            sheet.add_data_validation(rule)

    guide = book.create_sheet("Instructions")
    guide.column_dimensions["A"].width = 22
    guide.column_dimensions["B"].width = 80
    guide.append(["Column", "What to type"])
    for c in COLUMNS:
        guide.append([c[1] + (" *" if c[2] else ""), c[4]])
    for line in ["* means the column must be filled.", "One project on each row of the Projects sheet.",
                 "Do not change the headings. Use made-up (dummy) data while practising.",
                 "In SolarFlow: Settings → Data import → upload, check, then Import valid rows."]:
        guide.append(["", line])
    for number in (1, 2):
        guide.cell(1, number).font = Font(bold=True)
    for line in guide.iter_rows():
        for cell in line:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    output = BytesIO()
    book.save(output)
    return output.getvalue()


def _cell(value):
    return ILLEGAL_CHARACTERS_RE.sub("", value) if isinstance(value, str) else value
