"""The editable dropdown lists: enquiry sources, system types, issue types and so on."""

import json
from datetime import datetime

import database

# list -> (title, the places where its values are saved)
LISTS = {
    "source": ("Enquiry source", [("enquiries", "source")]),
    "customer_type": ("Customer type", [("enquiries", "customer_type")]),
    "business_type": ("Business type", [("enquiries", "business_type")]),
    "system_type": ("System type", [("enquiries", "system_type"), ("quotations", "system_type"),
                                    ("default_items", "system_type"),
                                    ("projects", "system_type")]),
    "issue_type": ("Service issue type", [("service_tickets", "issue_type")]),
    "site_area": ("Site area", [("enquiries", "site_area")]),
    "brand": ("Material brand", [("default_items", "brand")]),  # also inside quotation items
}
# The app has a rule that depends on this value, so it stays as it is
PROTECTED = {("issue_type", "routine")}
NEEDED = ("source", "system_type", "issue_type")  # at least one must stay Active
RESERVED = {"all", "not set", "not chosen"}


def tidy(value):
    return " ".join(str(value or "").split())


def key(value):
    return tidy(value).lower()


def is_protected(row):
    return (row["list"], row["name_key"]) in PROTECTED


def rows(name):
    with database.connect() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM list_values WHERE list = ? ORDER BY id", (name,))]


def active(name):
    return [r["name"] for r in rows(name) if r["status"] == "Active"]


def first(name):
    return next(iter(active(name)), "")


def options(name, *keep):
    """The Active values, plus any value a record already has (so it is never lost)."""
    result = active(name)
    for value in keep:
        if value and value not in result:
            result.append(value)
    return result


def everything(name):
    """For filters: Active values, and Inactive ones that records still use."""
    return [r["name"] for r in rows(name) if r["status"] == "Active" or is_used(r)]


def _uses(conn, name, value_key):
    """Every saved use: (table, column, row id, old value)."""
    for table, column in LISTS[name][1]:
        for row in conn.execute(
                f"SELECT id, {column} AS value FROM {table} WHERE {column} IS NOT NULL"):
            if key(row["value"]) == value_key:
                yield table, column, row["id"], row["value"]
    if name == "brand":
        for row in conn.execute("SELECT id, items FROM quotations"):
            for item in json.loads(row["items"] or "[]"):
                if key(item.get("brand")) == value_key:
                    yield "quotations", "items", row["id"], item["brand"]


def is_used(row):
    with database.connect() as conn:
        return next(_uses(conn, row["list"], row["name_key"]), None) is not None


def _check(conn, name, value, own_id=None):
    value = tidy(value)
    if not value:
        raise ValueError("Please type the value.")
    if key(value) in RESERVED:
        raise ValueError(f"'{value}' is used by the app itself. Please type another.")
    other = conn.execute(
        "SELECT name FROM list_values WHERE list = ? AND name_key = ? AND id IS NOT ?",
        (name, key(value), own_id)).fetchone()
    if other:
        raise ValueError(f"'{other['name']}' is already in this list.")
    return value


def add(name, value):
    with database.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        value = _check(conn, name, value)
        conn.execute(
            "INSERT INTO list_values (list, name, name_key) VALUES (?, ?, ?)",
            (name, value, key(value)))
    return value


def _row(conn, value_id):
    row = conn.execute("SELECT * FROM list_values WHERE id = ?", (value_id,)).fetchone()
    if row is None:
        raise ValueError("This value was not found.")
    return row


def _keep_one(conn, row):
    others = conn.execute(
        "SELECT count(*) FROM list_values WHERE list = ? AND status = 'Active' AND id != ?",
        (row["list"], row["id"])).fetchone()[0]
    if row["list"] in NEEDED and not others:
        raise ValueError("This list needs at least one Active value.")


def save(value_id, new_name, status):
    """Rename and/or deactivate. A new name is also written on the records that use it."""
    if status not in ("Active", "Inactive"):
        raise ValueError("Please choose Active or Inactive.")
    with database.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = _row(conn, value_id)
        new_name = _check(conn, row["list"], new_name, value_id)
        if is_protected(row) and (new_name != row["name"] or status != "Active"):
            raise ValueError(f"'{row['name']}' is needed by the app (AMC visits). Keep it as it is.")
        if status == "Inactive" and row["status"] == "Active":
            _keep_one(conn, row)
        conn.execute(
            "UPDATE list_values SET name = ?, name_key = ?, status = ? WHERE id = ?",
            (new_name, key(new_name), status, value_id))
        if new_name == row["name"]:
            return 0
        return _rename_records(conn, row, new_name)


def _rename_records(conn, row, new_name):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    changed = 0
    for table, column, row_id, old in list(_uses(conn, row["list"], row["name_key"])):
        if column == "items":
            saved = conn.execute("SELECT items FROM quotations WHERE id = ?", (row_id,)).fetchone()
            items = json.loads(saved["items"])
            for item in items:
                if key(item.get("brand")) == row["name_key"]:
                    item["brand"] = new_name
            conn.execute(
                "UPDATE quotations SET items = ? WHERE id = ?", (json.dumps(items), row_id))
        else:
            conn.execute(f"UPDATE {table} SET {column} = ? WHERE id = ?", (new_name, row_id))
        conn.execute(
            """INSERT INTO name_changes
               (changed_at, table_name, column_name, row_id, old_value, new_value, reason)
               VALUES (?, ?, ?, ?, ?, ?, 'List rename')""",
            (now, table, column, row_id, old, new_name))
        changed += 1
    return changed


def delete(value_id):
    with database.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = _row(conn, value_id)
        if is_protected(row):
            raise ValueError(f"'{row['name']}' is needed by the app and cannot be deleted.")
        if next(_uses(conn, row["list"], row["name_key"]), None):
            raise ValueError(f"'{row['name']}' is used in records. Make it Inactive instead.")
        if row["status"] == "Active":
            _keep_one(conn, row)
        conn.execute("DELETE FROM list_values WHERE id = ?", (value_id,))
