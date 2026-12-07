"""The rules of the Staff and Contacts lists, and of matching old typed names to them."""

import sqlite3
from datetime import datetime

import database

STAFF_ROLES = ["Sales", "Project manager", "Engineer", "Technician", "Accounts", "Admin"]
CONTACT_TYPES = ["Agent", "Contractor", "Customer reference", "Other"]
PERSON_STATUSES = ["Active", "Inactive"]
ADD_CONTACT = "➕ Add new contact"
AUTOMATIC_NAMES = {"system"}  # written by the app itself, not typed by anyone

# kind -> (table, the column holding the role or type, the list of roles or types)
LISTS = {"staff": ("staff", "role", STAFF_ROLES), "contact": ("contacts", "type", CONTACT_TYPES)}

# Every place where a name is saved: (table, column, what to call it, is it a technician?)
FIELDS = {
    "staff": [
        ("enquiries", "recorded_by", "Enquiry: recorded by", False),
        ("enquiries", "handled_by", "Enquiry: handled by", False),
        ("quotations", "handled_by", "Quotation: handled by", False),
        ("quotations", "prepared_by", "Quotation: prepared by", False),
        ("quotations", "approved_by", "Quotation: approved by", False),
        ("quotations", "contact_person", "Quotation: contact person", False),
        ("projects", "handled_by", "Project: handled by", False),
        ("projects", "site_manager", "Project: site manager", False),
        ("amc_visits", "technician", "AMC visit: technician", True),
        ("amc_visits", "saved_by", "AMC visit: report saved by", False),
        ("service_tickets", "technician", "Service: technician", True),
        ("service_tickets", "reported_by", "Service: reported by", False),
        ("enquiry_notes", "staff_name", "Enquiry notes", False),
        ("project_notes", "staff_name", "Project notes", False),
        ("ticket_notes", "staff_name", "Service notes", False),
        ("stage_history", "staff_name", "Project stage history", False),
        ("ticket_history", "staff_name", "Service status history", False),
        ("payments", "staff_name", "Project payments", False),
    ],
    "contact": [
        ("enquiries", "care_of", "Enquiry: care of", False),
        ("projects", "care_of", "Project: care of", False),
    ],
}
# Names saved on the Settings page
SETTING_NAMES = {
    "contact_person": "Settings: contact person", "prepared_by": "Settings: prepared by",
    "approved_by": "Settings: approved by", "signatory": "Settings: signed by",
}


def tidy(name):
    """Remove extra spaces."""
    return " ".join(str(name or "").split())


def key(name):
    """Two names with the same key are duplicates: case and extra spaces do not count."""
    return tidy(name).lower()


def match_key(name):
    """For matching old typed names: case and all spaces are ignored."""
    return "".join(str(name or "").split()).lower()


# ---------------------------------------------------------------- the two lists

def everyone(kind):
    table, group, _ = LISTS[kind]
    with database.connect() as conn:
        return [dict(r) for r in conn.execute(
            f"SELECT id, name, {group} AS grp, phone, status FROM {table} ORDER BY lower(name)")]


def active_names(kind="staff", technicians=False):
    return [p["name"] for p in everyone(kind)
            if p["status"] == "Active" and (not technicians or p["grp"] == "Technician")]


def find(people, typed):
    """The person a typed name belongs to, or None."""
    exact = next((p for p in people if key(p["name"]) == key(typed)), None)
    if exact:
        return exact
    close = [p for p in people if match_key(p["name"]) == match_key(typed)]
    return close[0] if len(close) == 1 else None


def _check(conn, kind, name, group, phone, status, own_id=None):
    table, _, groups = LISTS[kind]
    word = "staff member" if kind == "staff" else "contact"
    name, phone = tidy(name), tidy(phone)
    if not name:
        raise ValueError("Please type the name.")
    if name == ADD_CONTACT or key(name) in AUTOMATIC_NAMES:
        raise ValueError("That name is used by the app itself. Please type another.")
    if group not in groups:
        raise ValueError("Please choose the role." if kind == "staff" else "Please choose the type.")
    if status not in PERSON_STATUSES:
        raise ValueError("Please choose Active or Inactive.")
    if phone and (len(database.phone_key(phone)) < 10
                  or any(c not in "0123456789+-() " for c in phone)):
        raise ValueError("A phone number needs at least 10 digits (or leave it empty).")
    other = conn.execute(
        f"SELECT name FROM {table} WHERE name_key = ? AND id IS NOT ?", (key(name), own_id)
    ).fetchone()
    if other:
        raise ValueError(f"A {word} called '{other['name']}' already exists.")
    return name, phone or None


def _insert(conn, kind, name, group, phone, status):
    table, column, _ = LISTS[kind]
    name, phone = _check(conn, kind, name, group, phone, status)
    return conn.execute(
        f"INSERT INTO {table} (name, name_key, {column}, phone, status) VALUES (?, ?, ?, ?, ?)",
        (name, key(name), group, phone, status)).lastrowid


def add(kind, name, group, phone="", status="Active"):
    """Returns the tidied name."""
    with database.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        _insert(conn, kind, name, group, phone, status)
    return tidy(name)


def update(kind, person_id, name, group, phone, status):
    """Save changes. A new spelling of the name is also written on the old records."""
    table, column, _ = LISTS[kind]
    with database.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        old = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (person_id,)).fetchone()
        if old is None:
            raise ValueError("This record was not found.")
        name, phone = _check(conn, kind, name, group, phone, status, person_id)
        conn.execute(
            f"UPDATE {table} SET name = ?, name_key = ?, {column} = ?, phone = ?, status = ? "
            "WHERE id = ?", (name, key(name), group, phone, status, person_id))
        if name != old["name"]:
            return _rewrite(conn, kind, lambda v: key(v) == key(old["name"]), name, "Renamed")
    return 0


# ---------------------------------------------------------------- where names are used

def _saved_names(conn, kind):
    """Every saved name: (table, column, row id, value, label, is technician)."""
    for table, column, label, technician in FIELDS[kind]:
        for row in conn.execute(
                f"SELECT id, {column} AS value FROM {table} WHERE trim(coalesce({column}, '')) != ''"):
            yield table, column, row["id"], row["value"], label, technician
    if kind == "staff":
        for setting, label in SETTING_NAMES.items():
            row = conn.execute("SELECT value FROM settings WHERE key = ?", (setting,)).fetchone()
            if row and tidy(row["value"]):
                yield "settings", setting, None, row["value"], label, False


def typed_names(kind):
    """Saved names grouped together: {match key: spellings, places, technician}."""
    found = {}
    with database.connect() as conn:
        for _, _, _, value, label, technician in _saved_names(conn, kind):
            if key(value) in AUTOMATIC_NAMES:
                continue
            item = found.setdefault(
                match_key(value), {"spellings": {}, "places": {}, "technician": False})
            item["spellings"][value] = item["spellings"].get(value, 0) + 1
            item["places"][label] = item["places"].get(label, 0) + 1
            item["technician"] = item["technician"] or technician
    for code, item in found.items():
        item["key"] = code
        item["name"] = max(item["spellings"], key=item["spellings"].get)
        item["count"] = sum(item["places"].values())
    return found


def unmatched(kind):
    people = everyone(kind)
    return sorted(
        (i for i in typed_names(kind).values() if not find(people, i["name"])),
        key=lambda i: i["name"].lower())


def other_spellings(kind):
    """Names that match someone but are written differently: (item, person)."""
    people = everyone(kind)
    result = []
    for item in typed_names(kind).values():
        person = find(people, item["name"])
        if person and any(s != person["name"] for s in item["spellings"]):
            result.append((item, person))
    return result


def _rewrite(conn, kind, wanted, new_name, why):
    """Change saved names. Each old value is written in a log first, so nothing is lost."""
    changed = 0
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    for table, column, row_id, value, _, _ in list(_saved_names(conn, kind)):
        if value == new_name or not wanted(value):
            continue
        conn.execute(
            """INSERT INTO name_changes
               (changed_at, table_name, column_name, row_id, old_value, new_value, reason)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (now, table, column, row_id, value, new_name, why))
        if table == "settings":
            conn.execute("UPDATE settings SET value = ? WHERE key = ?", (new_name, column))
        else:
            conn.execute(f"UPDATE {table} SET {column} = ? WHERE id = ?", (new_name, row_id))
        changed += 1
    return changed


def map_name(kind, typed_key, person_id):
    """Confirmed by the user: write this person's name wherever the typed name was saved."""
    table = LISTS[kind][0]
    with database.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        person = conn.execute(f"SELECT name FROM {table} WHERE id = ?", (person_id,)).fetchone()
        if person is None:
            raise ValueError("Please choose who this is.")
        return _rewrite(
            conn, kind, lambda v: match_key(v) == typed_key, person["name"], "Fix old names")


def create_and_map(kind, typed_key, name, group, phone="", status="Active"):
    """Add the person and fix the old records in one step: both happen, or neither."""
    with database.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        _insert(conn, kind, name, group, phone, status)
        return _rewrite(
            conn, kind, lambda v: match_key(v) == typed_key, tidy(name), "Fix old names")


# ---------------------------------------------------------------- deleting staff

def is_used(person):
    if match_key(person["name"]) in typed_names("staff"):
        return True
    marker = f" by {person['name']}:".lower()  # written on cancelled payments and costs
    with database.connect() as conn:
        return any(
            marker in row[0].lower()
            for table in ("payments", "project_costs")
            for row in conn.execute(f"SELECT cancelled FROM {table} WHERE cancelled IS NOT NULL"))


def delete_staff(person_id):
    person = next((p for p in everyone("staff") if p["id"] == person_id), None)
    if person is None:
        raise ValueError("This staff member was not found.")
    if is_used(person):
        raise ValueError(
            f"{person['name']} is used in records, so cannot be deleted. Make them Inactive.")
    with database.connect() as conn:
        conn.execute("DELETE FROM staff WHERE id = ?", (person_id,))


def a_staff_name():
    """Someone to put on made-up practice records."""
    return next(iter(active_names()), "System")
