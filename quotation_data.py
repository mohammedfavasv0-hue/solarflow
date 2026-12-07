"""Saving and reading quotations and settings."""

import json
import math
from datetime import date, datetime

import database
import lists

QUOTATION_STATUSES = ["Draft", "Sent", "Confirmed", "Rejected"]
MANUAL_STATUSES = ["Draft", "Sent"]  # "Confirmed" and "Rejected" only through buttons
OPEN_STATUSES = ("Draft", "Sent")

# Columns a person can change on the Quotation page
TEXT_FIELDS = [
    "option_letter", "system_type", "site", "customer", "phone", "consumer_no",
    "prepared_by", "approved_by", "contact_person", "handled_by", "module_type",
    "tilt_angle", "inverter_warranty", "system_warranty", "module_warranty_1",
    "module_warranty_2", "terms", "scope_text", "completion_text", "warranty_text",
]
NUMBER_FIELDS = [
    "kw", "units_month", "area_sqft", "gen_day", "package_price",
    "pay_advance", "pay_delivery", "pay_commission",
]
BOQ_KEYS = ["item", "brand", "make", "qty", "remark"]


# ---------------------------------------------------------------- settings

def get_settings():
    with database.connect() as conn:
        saved = {r["key"]: r["value"] for r in conn.execute("SELECT * FROM settings")}
    return {**database.DEFAULT_SETTINGS, **saved}


def save_settings(values):
    merged = {**get_settings(), **values}
    check_split(merged["pay_advance"], merged["pay_delivery"], merged["pay_commission"])
    _whole_number(merged["validity_days"], "Validity (days)")
    _whole_number(merged["ref_first_number"], "First reference number")
    _whole_number(merged["stage_days_limit"], "Days allowed in one stage")
    if not str(merged["payment_grace_days"]).strip().isdigit():
        raise ValueError("Days before a payment is overdue must be a whole number, 0 or more.")
    _whole_number(merged["amc_interval_months"], "Months between AMC visits")
    _whole_number(merged["amc_free_years"], "Free AMC years")
    _whole_number(merged["service_overdue_days"], "Days before a ticket is overdue")
    for key, label in [("units_per_kw", "Units per kW"), ("area_per_kw", "Area per kW"),
                       ("gen_per_kw", "Generation per kW"), ("panel_watts", "Panel watts")]:
        _positive_number(merged[key], label)
    email = str(merged["company_email"]).strip()
    if email and ("@" not in email or " " in email):
        raise ValueError("Please check the company email, or leave it empty.")
    if int(merged["amc_free_years"]) > 25:
        raise ValueError("The free AMC period cannot be more than 25 years.")
    if int(merged["amc_interval_months"]) > 12 * int(merged["amc_free_years"]):
        raise ValueError("The months between visits cannot be longer than the whole free period.")
    with database.connect() as conn:
        conn.executemany(
            """INSERT INTO settings (key, value) VALUES (?, ?)
               ON CONFLICT (key) DO UPDATE SET value = excluded.value""",
            [(key, str(value).strip()) for key, value in values.items()],
        )


def get_default_items():
    with database.connect() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM default_items ORDER BY id")]


def save_default_items(rows):
    clean = []
    for row in rows:
        values = {k: _text(row.get(k)) for k in ["system_type"] + BOQ_KEYS}
        if not any(values[k] for k in BOQ_KEYS):
            continue
        if not values["item"]:
            raise ValueError("Every default item needs a name in the 'item' column.")
        values["system_type"] = values["system_type"] or "All"
        for k in ["kw_from", "kw_to"]:
            text = _text(row.get(k))
            values[k] = float(text) if text else None
            if values[k] is not None and values[k] < 0:
                raise ValueError("kW cannot be below 0.")
        if None not in (values["kw_from"], values["kw_to"]) and values["kw_from"] > values["kw_to"]:
            raise ValueError(f"'{values['item']}': 'From kW' is bigger than 'To kW'.")
        clean.append(values)
    with database.connect() as conn:
        conn.execute("DELETE FROM default_items")
        conn.executemany(
            """INSERT INTO default_items
               (system_type, item, brand, make, qty, remark, kw_from, kw_to)
               VALUES (:system_type, :item, :brand, :make, :qty, :remark, :kw_from, :kw_to)""",
            clean,
        )


# ---------------------------------------------------------------- calculations

def _positive_number(value, label):
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = 0
    if not 0 < number < float("inf"):
        raise ValueError(f"{label} must be a number bigger than 0.")
    return number


def technical_values(kw):
    settings = get_settings()
    return {
        "units_month": kw * float(settings["units_per_kw"]),
        "area_sqft": kw * float(settings["area_per_kw"]),
        "gen_day": kw * float(settings["gen_per_kw"]),
    }


def panel_count(kw):
    # round() first, so tiny computer rounding errors do not add an extra panel
    return math.ceil(round(kw * 1000 / float(get_settings()["panel_watts"]), 6))


def default_boq(system_type, kw):
    def fill(text):
        return (text or "").replace("{kw}", f"{kw:g}").replace("{panels}", str(panel_count(kw)))

    return [
        {k: fill(row[k]) for k in BOQ_KEYS}
        for row in get_default_items()
        if row["system_type"] in ("All", system_type)
        and (row["kw_from"] is None or kw >= row["kw_from"])
        and (row["kw_to"] is None or kw <= row["kw_to"])
    ]


def grand_total(package_price, scope_items):
    return round((package_price or 0) + sum(s["amount"] for s in scope_items), 2)


def payment_amounts(total, advance, delivery, commission):
    first = round(total * advance / 100, 2)
    second = round(total * delivery / 100, 2)
    # the last part takes any leftover paise, so the three always add up to the total
    third = round(total - first - second, 2) if commission else 0.0
    return first, second, third


def check_split(advance, delivery, commission):
    try:
        parts = [float(advance), float(delivery), float(commission)]
    except (TypeError, ValueError):
        raise ValueError("Please fill all three payment percentages.")
    if any(p < 0 for p in parts):
        raise ValueError("A payment percentage cannot be below 0.")
    if abs(sum(parts) - 100) > 0.001:
        raise ValueError(f"The payment split adds to {sum(parts):g}%. It must add to 100%.")


def financial_year(day):
    """India's financial year runs April to March: 5 Dec 2026 is in '26-27'."""
    start = day.year if day.month >= 4 else day.year - 1
    return f"{start % 100:02d}-{(start + 1) % 100:02d}"


def _text(value):
    # empty table cells can arrive as None or as NaN ("not a number")
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return ""
    return str(value).strip()


def _whole_number(value, label):
    if not str(value).strip().isdigit() or int(value) < 1:
        raise ValueError(f"{label} must be a whole number, 1 or more.")
    return int(value)


def clean_boq(rows):
    clean = [{k: _text(r.get(k)) for k in BOQ_KEYS} for r in rows]
    clean = [r for r in clean if any(r.values())]
    if any(not r["item"] for r in clean):
        raise ValueError("Every row in the bill of quantity needs an item name.")
    return clean


def clean_scope(rows):
    clean = []
    for row in rows:
        name, amount = _text(row.get("name")), row.get("amount")
        amount = 0.0 if _text(amount) == "" else float(amount)
        if not name and not amount:
            continue
        if not name:
            raise ValueError("Every customer scope amount needs a name.")
        if amount < 0:
            raise ValueError("A customer scope amount cannot be below 0.")
        clean.append({"name": name, "amount": amount})
    return clean


# ---------------------------------------------------------------- reading

def _unpack(row):
    q = dict(row)
    # older quotations have no brand column, so it is shown empty
    q["boq"] = [{k: r.get(k) or "" for k in BOQ_KEYS} for r in json.loads(q.pop("items") or "[]")]
    q["scope_items"] = json.loads(q["scope_items"] or "[]")
    return q


def get_quotations(search="", status="All", customer="All", date_from=None, date_to=None,
                   enquiry_id=None):
    with database.connect() as conn:
        rows = [_unpack(r) for r in conn.execute(
            """SELECT q.*, e.code AS enquiry_code, e.status AS enquiry_status,
                      p.code AS project_code
               FROM quotations q
               JOIN enquiries e ON e.id = q.enquiry_id
               LEFT JOIN projects p ON p.quotation_id = q.id
               ORDER BY q.quo_seq DESC, q.version DESC"""
        )]
    search = search.strip().lower()
    columns = ["code", "ref_no", "customer", "phone", "site", "enquiry_code", "handled_by"]
    return [
        q for q in rows
        if (not search or any(search in (q[c] or "").lower() for c in columns))
        and status in ("All", q["status"])
        and customer in ("All", q["customer"])
        and (not date_from or q["quote_date"] >= date_from.isoformat())
        and (not date_to or q["quote_date"] <= date_to.isoformat())
        and (enquiry_id is None or q["enquiry_id"] == enquiry_id)
    ]


def get_quotation(quotation_id):
    return next((q for q in get_quotations() if q["id"] == quotation_id), None)


def get_summary():
    """Each quotation number counts once: its confirmed version, or else its newest."""
    chosen = {}
    for q in get_quotations():  # newest version of each number comes first
        if q["quo_seq"] not in chosen or q["status"] == "Confirmed":
            chosen[q["quo_seq"]] = q
    rows = chosen.values()
    return {
        "total_value": sum(q["total"] for q in rows),
        "confirmed_value": sum(q["total"] for q in rows if q["status"] == "Confirmed"),
        "counts": {s: sum(q["status"] == s for q in rows) for s in QUOTATION_STATUSES},
    }


# ---------------------------------------------------------------- writing

def _insert(conn, values):
    columns = ", ".join(values)
    marks = ", ".join("?" for _ in values)
    cursor = conn.execute(
        f"INSERT INTO quotations ({columns}) VALUES ({marks})", list(values.values())
    )
    return cursor.lastrowid


def _get_enquiry(conn, enquiry_id):
    enquiry = conn.execute("SELECT * FROM enquiries WHERE id = ?", (enquiry_id,)).fetchone()
    if enquiry is None:
        raise ValueError("This enquiry was not found.")
    return enquiry


def _enquiry_for_new_quotation(conn, enquiry_id):
    enquiry = _get_enquiry(conn, enquiry_id)
    if enquiry["status"] in database.LOCKED_STATUSES:
        raise ValueError(f"The enquiry is {enquiry['status']} and locked.")
    _check_none_confirmed(conn, enquiry_id)
    return enquiry


def _check_none_confirmed(conn, enquiry_id):
    done = conn.execute(
        "SELECT code FROM quotations WHERE enquiry_id = ? AND status = 'Confirmed'",
        (enquiry_id,),
    ).fetchone()
    if done:
        raise ValueError(f"{done['code']} is already confirmed for this enquiry.")


def _mark_quoted(conn, enquiry):
    if enquiry["status"] not in database.LOCKED_STATUSES:
        conn.execute(
            "UPDATE enquiries SET status = 'Quoted', lost_reason = NULL WHERE id = ?",
            (enquiry["id"],),
        )


def create_quotation(enquiry_id, override_reason="", staff=""):
    """Make a new quotation from an enquiry. Returns (id, quotation number).

    Before the site visit this needs an override reason and a staff name.
    """
    settings = get_settings()
    today = date.today()
    usual_type = lists.first("system_type")
    override_reason, staff = override_reason.strip(), staff.strip()
    with database.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")  # two people can never get the same number
        enquiry = _enquiry_for_new_quotation(conn, enquiry_id)
        early = enquiry["status"] not in database.QUOTE_READY_STATUSES
        if early and not (override_reason and staff):
            raise ValueError(
                "Do the site visit first. To override, type your name and a reason."
            )
        number = conn.execute("SELECT coalesce(max(quo_seq), 0) + 1 FROM quotations").fetchone()[0]
        fy = financial_year(today)
        ref_seq = conn.execute(
            "SELECT coalesce(max(ref_seq), 0) + 1 FROM quotations WHERE ref_fy = ?", (fy,)
        ).fetchone()[0]
        ref_seq = max(ref_seq, int(settings["ref_first_number"]))
        earlier = conn.execute(
            "SELECT count(DISTINCT quo_seq) FROM quotations WHERE enquiry_id = ?", (enquiry_id,)
        ).fetchone()[0]
        kw = enquiry["kw"] or 0
        system_type = enquiry["system_type"] or usual_type
        code = f"QUO-{number:03d}"
        values = {
            "code": code, "enquiry_id": enquiry_id, "quo_seq": number, "version": 1,
            "option_letter": chr(ord("A") + earlier % 26),
            "ref_no": f"{settings['ref_prefix']}/{ref_seq:03d}/{fy}",
            "ref_fy": fy, "ref_seq": ref_seq,
            "quote_date": today.isoformat(), "created_on": today.isoformat(),
            "status": "Draft", "validity_days": int(settings["validity_days"]),
            "system_type": system_type, "kw": kw, "site": enquiry["site"],
            "customer": enquiry["customer"], "phone": enquiry["phone"],
            "handled_by": enquiry["handled_by"], "consumer_no": "Nill",
            **technical_values(kw),
            "items": json.dumps(default_boq(system_type, kw)),
            "package_price": 0, "scope_items": settings["scope_defaults"],
            "total": grand_total(0, json.loads(settings["scope_defaults"])),
        }
        for key in ["prepared_by", "approved_by", "contact_person", "module_type", "tilt_angle",
                    "inverter_warranty", "system_warranty", "module_warranty_1",
                    "module_warranty_2", "terms", "scope_text", "completion_text",
                    "warranty_text"]:
            values[key] = settings[key]
        for key in ["pay_advance", "pay_delivery", "pay_commission"]:
            values[key] = float(settings[key])
        new_id = _insert(conn, values)
        if early:  # keep a record of who skipped the site visit, and why
            conn.execute(
                """INSERT INTO enquiry_notes (enquiry_id, note, staff_name, created_at)
                   VALUES (?, ?, ?, ?)""",
                (enquiry_id,
                 f"{code} created before the site visit (status {enquiry['status']}). "
                 f"Override reason: {override_reason}",
                 staff, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
            )
        _mark_quoted(conn, enquiry)
        return new_id, code


def revise_quotation(quotation_id):
    """Copy a quotation as the next version. Returns (id, quotation number)."""
    with database.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        old = conn.execute("SELECT * FROM quotations WHERE id = ?", (quotation_id,)).fetchone()
        if old is None:
            raise ValueError("This quotation was not found.")
        enquiry = _enquiry_for_new_quotation(conn, old["enquiry_id"])
        version = conn.execute(
            "SELECT max(version) + 1 FROM quotations WHERE quo_seq = ?", (old["quo_seq"],)
        ).fetchone()[0]
        code = f"QUO-{old['quo_seq']:03d}-V{version}"
        today = date.today().isoformat()
        values = dict(old)
        del values["id"]
        values.update(code=code, version=version, status="Draft", rejection_reason=None,
                      quote_date=today, created_on=today)
        new_id = _insert(conn, values)
        _mark_quoted(conn, enquiry)
        return new_id, code


def check_quotation(fields):
    """Tidy up everything typed on the Quotation page, and complain if something is wrong."""
    clean = {k: _text(fields.get(k)) for k in TEXT_FIELDS}
    for key in NUMBER_FIELDS:
        value = fields.get(key)
        if value is None:
            raise ValueError(f"Please fill in: {key.replace('_', ' ')}.")
        if value < 0:
            raise ValueError(f"{key.replace('_', ' ')} cannot be below 0.")
        clean[key] = float(value)
    if not clean["customer"]:
        raise ValueError("Please type the customer name.")
    if len(database.phone_key(clean["phone"])) < 10:
        raise ValueError("Please type a phone number with at least 10 digits.")
    if clean["kw"] <= 0:
        raise ValueError("kW must be more than 0.")
    if not clean["option_letter"]:
        raise ValueError("Please type the option (A, B ...).")
    if not fields.get("quote_date"):
        raise ValueError("Please choose the quotation date.")
    clean["quote_date"] = fields["quote_date"].isoformat()
    clean["validity_days"] = _whole_number(fields.get("validity_days") or "", "Validity (days)")
    check_split(clean["pay_advance"], clean["pay_delivery"], clean["pay_commission"])
    status = fields.get("status")
    if status not in MANUAL_STATUSES:
        raise ValueError("Unknown status.")
    clean["status"] = status
    scope = clean_scope(fields.get("scope_items", []))
    clean["scope_items"] = json.dumps(scope)
    clean["items"] = json.dumps(clean_boq(fields.get("boq", [])))
    clean["total"] = grand_total(clean["package_price"], scope)
    return clean


def update_quotation(quotation_id, fields):
    clean = check_quotation(fields)
    with database.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        old = _check_open(conn, quotation_id)
        assignments = ", ".join(f"{column} = ?" for column in clean)
        conn.execute(
            f"UPDATE quotations SET {assignments} WHERE id = ?",
            list(clean.values()) + [quotation_id],
        )
        if clean["status"] == "Sent":
            _mark_quoted(conn, _get_enquiry(conn, old["enquiry_id"]))


def _check_open(conn, quotation_id):
    """Return the quotation, but only if it is still Draft or Sent."""
    row = conn.execute("SELECT * FROM quotations WHERE id = ?", (quotation_id,)).fetchone()
    if row is None:
        raise ValueError("This quotation was not found.")
    if row["status"] == "Confirmed":
        raise ValueError(f"{row['code']} is already confirmed and locked.")
    if row["status"] == "Rejected":
        raise ValueError(f"{row['code']} is Rejected and locked.")
    return row


def rejection_loses_enquiry(quotation):
    """True if rejecting this one leaves the enquiry with nothing open, so it is Lost."""
    return (
        quotation["enquiry_status"] not in database.LOCKED_STATUSES
        and not other_open_quotations(quotation)
    )


def reject_quotation(quotation_id, reason):
    """Reject with a reason. Returns True if the enquiry became Lost."""
    reason = reason.strip()
    if not reason:
        raise ValueError("Please type why the quotation was rejected.")
    with database.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        q = _check_open(conn, quotation_id)
        conn.execute(
            "UPDATE quotations SET status = 'Rejected', rejection_reason = ? WHERE id = ?",
            (reason, quotation_id),
        )
        enquiry = _get_enquiry(conn, q["enquiry_id"])
        if enquiry["status"] in database.LOCKED_STATUSES:
            return False
        still_alive = conn.execute(
            """SELECT 1 FROM quotations
               WHERE enquiry_id = ? AND status IN ('Draft', 'Sent', 'Confirmed')""",
            (enquiry["id"],),
        ).fetchone()
        if still_alive:
            _mark_quoted(conn, enquiry)
            return False
        conn.execute(
            "UPDATE enquiries SET status = 'Lost', lost_reason = ? WHERE id = ?",
            (reason, enquiry["id"]),
        )
        return True


def other_open_quotations(quotation):
    return [
        q for q in get_quotations(enquiry_id=quotation["enquiry_id"])
        if q["id"] != quotation["id"] and q["status"] in OPEN_STATUSES
    ]


def confirm_quotation(quotation_id):
    """Confirm, create the project, and reject the enquiry's other open quotations.

    The screen asks first. An old project without a quotation is linked, not copied.
    Returns (project number, True if an existing project was linked).
    """
    with database.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        q = _check_open(conn, quotation_id)
        if q["total"] <= 0 or not q["package_price"]:
            raise ValueError("Please enter the package price before confirming.")
        enquiry = _get_enquiry(conn, q["enquiry_id"])
        if enquiry["status"] == "Lost":
            raise ValueError("The enquiry is Lost and locked.")
        _check_none_confirmed(conn, enquiry["id"])
        advance = payment_amounts(
            q["total"], q["pay_advance"], q["pay_delivery"], q["pay_commission"]
        )[0]
        money = (quotation_id, q["total"], advance, round(q["total"] - advance, 2))
        project = conn.execute(
            "SELECT * FROM projects WHERE enquiry_id = ?", (enquiry["id"],)
        ).fetchone()
        if project:
            conn.execute(
                """UPDATE projects SET quotation_id = ?, order_value = ?, advance = ?,
                       balance = ?, kw = ?,
                       care_of = coalesce(care_of, ?), handled_by = coalesce(handled_by, ?)
                   WHERE id = ?""",
                (*money, q["kw"], enquiry["care_of"], q["handled_by"] or None, project["id"]),
            )
            code = project["code"]
            database.set_payment_split(conn, project["id"])
        else:
            cursor = conn.execute(
                """INSERT INTO projects
                   (quotation_id, order_value, advance, balance, enquiry_id, customer, phone,
                    site, kw, care_of, handled_by, created_on)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (*money, enquiry["id"], q["customer"], q["phone"], q["site"], q["kw"],
                 enquiry["care_of"], q["handled_by"] or None, date.today().isoformat()),
            )
            project_id = cursor.lastrowid
            code = f"PRJ-{project_id:03d}"
            conn.execute("UPDATE projects SET code = ? WHERE id = ?", (code, project_id))
            database.start_project(conn, project_id)
        conn.execute("UPDATE quotations SET status = 'Confirmed' WHERE id = ?", (quotation_id,))
        database.reject_open_quotations(
            conn, enquiry["id"], f"{q['code']} was confirmed instead", keep_id=quotation_id
        )
        conn.execute(
            "UPDATE enquiries SET status = 'Confirmed', lost_reason = NULL WHERE id = ?",
            (enquiry["id"],),
        )
        return code, project is not None
