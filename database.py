"""Everything that talks to the database lives in this file."""

import calendar
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path

DB_PATH = Path(__file__).parent / "solarflow.db"

ENQUIRY_STATUSES = ["New", "Contacted", "Site Visit", "Quoted", "Confirmed", "Lost"]
# "Quoted" and "Confirmed" are set by quotations, so they are not chosen by hand
MANUAL_STATUSES = ["New", "Contacted", "Site Visit", "Lost"]
LOCKED_STATUSES = ("Confirmed", "Lost")  # only notes can be added
QUOTE_READY_STATUSES = ("Site Visit", "Quoted")
ENQUIRY_SOURCES = ["Phone Call", "Website", "Referral", "Walk-in", "Social Media", "Other"]
CUSTOMER_TYPES = ["Home", "Commercial", "Industrial"]
BUSINESS_TYPES = ["Project", "Retail", "Wholesale"]
SYSTEM_TYPES = ["On-grid", "Off-grid", "Hybrid"]

# Columns added in version 2 of the database
NEW_ENQUIRY_COLUMNS = [
    "recorded_by",
    "handled_by",
    "care_of",
    "customer_type",
    "business_type",
    "system_type",
    "email",
    "address",
]
# Columns added in version 3 of the database
FOLLOW_UP_COLUMNS = ["follow_up_date", "next_action"]
# Every column a person is allowed to type or change
EDITABLE_COLUMNS = (
    ["customer", "phone", "site", "kw", "source"] + NEW_ENQUIRY_COLUMNS + FOLLOW_UP_COLUMNS
    + ["site_visit_date"]  # added in version 6
    + ["site_area"]        # added in version 10
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS enquiries (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    code         TEXT UNIQUE,                       -- ENQ-001
    customer     TEXT NOT NULL,
    phone        TEXT NOT NULL,
    site         TEXT,
    kw           REAL,
    source       TEXT,
    status       TEXT NOT NULL DEFAULT 'New',
    lost_reason  TEXT,
    created_on   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS quotations (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    code         TEXT UNIQUE,                       -- QUO-001
    enquiry_id   INTEGER NOT NULL REFERENCES enquiries(id),
    items        TEXT,                              -- list of items and rates
    total        REAL NOT NULL DEFAULT 0,
    status       TEXT NOT NULL DEFAULT 'Draft'
                 CHECK (status IN ('Draft', 'Sent', 'Confirmed', 'Rejected')),
    created_on   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    code         TEXT UNIQUE,                       -- PRJ-001
    quotation_id INTEGER NOT NULL REFERENCES quotations(id),
    order_value  REAL NOT NULL DEFAULT 0,
    advance      REAL NOT NULL DEFAULT 0,
    budget       REAL NOT NULL DEFAULT 0,
    stage        TEXT,
    actual_cost  REAL NOT NULL DEFAULT 0,
    balance      REAL NOT NULL DEFAULT 0,
    created_on   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS amc (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    code             TEXT UNIQUE,                   -- AMC-001
    project_id       INTEGER NOT NULL REFERENCES projects(id),
    start_date       TEXT NOT NULL,
    end_date         TEXT NOT NULL,                 -- 5 years after start
    last_service     TEXT,
    next_service_due TEXT,
    status           TEXT,
    created_on       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS service_tickets (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    code         TEXT UNIQUE,                       -- SRV-001
    project_id   INTEGER REFERENCES projects(id),
    amc_id       INTEGER REFERENCES amc(id),
    issue_type   TEXT,
    priority     TEXT,
    technician   TEXT,
    status       TEXT,
    cost         REAL NOT NULL DEFAULT 0,
    created_on   TEXT NOT NULL,
    CHECK (project_id IS NOT NULL OR amc_id IS NOT NULL)
);
"""

# Made-up people, only for practising.
SAMPLE_ENQUIRIES = [
    ("Ravi Kumar (Dummy)", "9000000001", "Kochi", 5.0, "Website", "New", None),
    ("Anita Joseph (Dummy)", "9000000002", "Thrissur", 3.0, "Referral", "Contacted", None),
    ("Green Mart (Dummy)", "9000000003", "Kozhikode", 20.0, "Phone Call", "Site Visit", None),
    ("Suresh Nair (Dummy)", "9000000004", "Palakkad", 8.0, "Walk-in", "Lost", "Price too high"),
]


@contextmanager
def connect():
    """Open the database, save the changes, then always close it."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        with conn:  # saves on success, undoes on error
            yield conn
    finally:
        conn.close()


def init_db():
    """Create the five tables. Add the sample enquiries only the very first time."""
    with connect() as conn:
        conn.executescript(SCHEMA)
        already_set_up = conn.execute("PRAGMA user_version").fetchone()[0]
        if not already_set_up:
            for row in SAMPLE_ENQUIRIES:
                _insert_enquiry(conn, *row)
            conn.execute("PRAGMA user_version = 1")
    _upgrade_to_version_2()
    _upgrade_to_version_3()
    _upgrade_to_version_4()
    _upgrade_to_version_5()
    _upgrade_to_version_6()
    _upgrade_to_version_7()
    _upgrade_to_version_8()
    _upgrade_to_version_9()
    _upgrade_to_version_10()
    _upgrade_to_version_11()
    expire_amcs()


# Starting values of the editable lists. Areas and brands are made up for practice.
LIST_SEEDS = {
    "source": ENQUIRY_SOURCES,
    "customer_type": CUSTOMER_TYPES,
    "business_type": BUSINESS_TYPES,
    "system_type": SYSTEM_TYPES,
    "issue_type": ["Breakdown", "Routine", "Warranty", "Other"],
    "site_area": ["Kochi", "Thrissur", "Kozhikode", "Palakkad"],
    "brand": ["Dummy Panel Co", "Dummy Inverter Co", "Dummy Cable Co"],
}
NEW_RULES = ["units_per_kw", "area_per_kw", "gen_per_kw", "panel_watts", "company_email",
             "template_file"]


def _upgrade_to_version_10():
    """Editable lists, site area, material brand and kW range, and more settings."""
    with connect() as conn:
        if conn.execute("PRAGMA user_version").fetchone()[0] >= 10:
            return
        _backup(conn, 10)
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("PRAGMA user_version").fetchone()[0] >= 10:
            return
        conn.execute(
            """CREATE TABLE list_values (
                   id       INTEGER PRIMARY KEY AUTOINCREMENT,
                   list     TEXT NOT NULL,
                   name     TEXT NOT NULL,
                   name_key TEXT NOT NULL,
                   status   TEXT NOT NULL DEFAULT 'Active',
                   UNIQUE (list, name_key)
               )"""
        )
        for table, column, kind in [
            ("enquiries", "site_area", "TEXT"), ("default_items", "brand", "TEXT"),
            ("default_items", "kw_from", "REAL"), ("default_items", "kw_to", "REAL"),
        ]:
            if column not in {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
        insert = "INSERT OR IGNORE INTO list_values (list, name, name_key) VALUES (?, ?, ?)"
        for name, values in LIST_SEEDS.items():
            conn.executemany(insert, [(name, v, v.lower()) for v in values])
        # anything already saved on a record is added too, so no value goes missing
        for name, table, column in [
            ("source", "enquiries", "source"), ("customer_type", "enquiries", "customer_type"),
            ("business_type", "enquiries", "business_type"),
            ("system_type", "enquiries", "system_type"),
            ("system_type", "quotations", "system_type"),
            ("issue_type", "service_tickets", "issue_type"),
        ]:
            for row in conn.execute(f"SELECT DISTINCT {column} FROM {table}").fetchall():
                value = " ".join((row[0] or "").split())
                if value:
                    conn.execute(insert, (name, value, value.lower()))
        conn.executemany(
            "INSERT OR IGNORE INTO settings VALUES (?, ?)",
            [(key, DEFAULT_SETTINGS[key]) for key in NEW_RULES],
        )
        conn.execute("PRAGMA user_version = 10")


def _upgrade_to_version_11():
    """Importing old projects: batches, old numbers and opening payments. Only adds."""
    with connect() as conn:
        if conn.execute("PRAGMA user_version").fetchone()[0] >= 11:
            return
        _backup(conn, 11)
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("PRAGMA user_version").fetchone()[0] >= 11:
            return
        conn.execute(
            """CREATE TABLE import_batches (
                   id             INTEGER PRIMARY KEY AUTOINCREMENT,
                   file_name      TEXT NOT NULL,
                   imported_at    TEXT NOT NULL,
                   rows_total     INTEGER NOT NULL,
                   rows_imported  INTEGER NOT NULL,
                   rows_error     INTEGER NOT NULL,
                   rows_duplicate INTEGER NOT NULL,
                   rows_warning   INTEGER NOT NULL,
                   visit_choice   TEXT,
                   undone_at      TEXT
               )"""
        )
        for table, column, kind in [
            ("projects", "batch_id", "INTEGER REFERENCES import_batches(id)"),
            ("projects", "old_project_no", "TEXT"),
            ("projects", "old_project_key", "TEXT"),      # for spotting the same number again
            ("projects", "system_type", "TEXT"),
            ("projects", "import_snapshot", "TEXT"),      # how it looked just after the import
            ("payments", "opening", "INTEGER NOT NULL DEFAULT 0"),
        ]:
            if column not in {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
        conn.execute(
            """CREATE UNIQUE INDEX one_old_project ON projects (old_project_key)
               WHERE old_project_key IS NOT NULL"""
        )
        # a project still needs a quotation, unless it came from an import
        conn.execute("DROP TRIGGER IF EXISTS projects_need_quotation")
        conn.execute(
            """CREATE TRIGGER projects_need_quotation BEFORE INSERT ON projects
               WHEN NEW.quotation_id IS NULL AND NEW.batch_id IS NULL
               BEGIN SELECT RAISE(ABORT, 'A project needs a confirmed quotation'); END"""
        )
        conn.execute("PRAGMA user_version = 11")


# Made-up people for practising
DUMMY_STAFF = [
    ("Asha Menon (Dummy)", "Sales", "9000000101"),
    ("Rahul Das (Dummy)", "Project manager", "9000000102"),
    ("Meera Nair (Dummy)", "Engineer", "9000000103"),
    ("Vinu Raj (Dummy)", "Technician", "9000000104"),
    ("Sanjay Pillai (Dummy)", "Technician", "9000000105"),
]


def _upgrade_to_version_9():
    """The Staff and Contacts lists. Old typed names are not touched."""
    with connect() as conn:
        if conn.execute("PRAGMA user_version").fetchone()[0] >= 9:
            return
        _backup(conn, 9)
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("PRAGMA user_version").fetchone()[0] >= 9:
            return
        for table, group in [("staff", "role"), ("contacts", "type")]:
            conn.execute(
                f"""CREATE TABLE {table} (
                        id       INTEGER PRIMARY KEY AUTOINCREMENT,
                        name     TEXT NOT NULL,
                        name_key TEXT NOT NULL UNIQUE,   -- lower case, single spaces
                        {group}     TEXT NOT NULL,
                        phone    TEXT,
                        status   TEXT NOT NULL DEFAULT 'Active'
                    )"""
            )
        conn.execute(
            """CREATE TABLE name_changes (
                   id          INTEGER PRIMARY KEY AUTOINCREMENT,
                   changed_at  TEXT NOT NULL,
                   table_name  TEXT NOT NULL,
                   column_name TEXT NOT NULL,
                   row_id      INTEGER,
                   old_value   TEXT NOT NULL,
                   new_value   TEXT NOT NULL,
                   reason      TEXT NOT NULL
               )"""
        )
        # who saved the report notes of an AMC visit
        if "saved_by" not in {r["name"] for r in conn.execute("PRAGMA table_info(amc_visits)")}:
            conn.execute("ALTER TABLE amc_visits ADD COLUMN saved_by TEXT")
        conn.executemany(
            "INSERT INTO staff (name, name_key, role, phone) VALUES (?, ?, ?, ?)",
            [(name, name.lower(), role, phone) for name, role, phone in DUMMY_STAFF],
        )
        conn.execute("PRAGMA user_version = 9")


def _upgrade_to_version_8():
    """Service tickets: more details, parts used, notes and status history."""
    with connect() as conn:
        if conn.execute("PRAGMA user_version").fetchone()[0] >= 8:
            return
        _backup(conn, 8)
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("PRAGMA user_version").fetchone()[0] >= 8:
            return
        existing = {row["name"] for row in conn.execute("PRAGMA table_info(service_tickets)")}
        # the old 'cost' column is used as the total of a paid ticket
        for column, kind in [
            ("reported_on", "TEXT"),
            ("customer", "TEXT"),
            ("phone", "TEXT"),
            ("site", "TEXT"),
            ("description", "TEXT"),
            ("reported_by", "TEXT"),
            ("planned_date", "TEXT"),
            ("resolution_notes", "TEXT"),
            ("closed_date", "TEXT"),
            ("charge", "TEXT NOT NULL DEFAULT 'Free'"),
            ("service_charge", "REAL NOT NULL DEFAULT 0"),
            ("payment_status", "TEXT"),
            ("received_date", "TEXT"),
            ("visit_id", "INTEGER REFERENCES amc_visits(id)"),
        ]:
            if column not in existing:
                conn.execute(f"ALTER TABLE service_tickets ADD COLUMN {column} {kind}")
        # one AMC visit cannot have two unfinished tickets
        conn.execute(
            """CREATE UNIQUE INDEX one_open_ticket_per_visit ON service_tickets (visit_id)
               WHERE status != 'Closed'"""
        )
        conn.execute(
            """CREATE TABLE ticket_parts (
                   id        INTEGER PRIMARY KEY AUTOINCREMENT,
                   ticket_id INTEGER NOT NULL REFERENCES service_tickets(id),
                   name      TEXT NOT NULL,
                   quantity  REAL NOT NULL,
                   cost      REAL NOT NULL          -- cost of one item
               )"""
        )
        conn.execute(
            """CREATE TABLE ticket_notes (
                   id         INTEGER PRIMARY KEY AUTOINCREMENT,
                   ticket_id  INTEGER NOT NULL REFERENCES service_tickets(id),
                   created_at TEXT NOT NULL,
                   staff_name TEXT NOT NULL,
                   note       TEXT NOT NULL
               )"""
        )
        conn.execute(
            """CREATE TABLE ticket_history (
                   id          INTEGER PRIMARY KEY AUTOINCREMENT,
                   ticket_id   INTEGER NOT NULL REFERENCES service_tickets(id),
                   changed_at  TEXT NOT NULL,
                   from_status TEXT,
                   to_status   TEXT NOT NULL,
                   staff_name  TEXT NOT NULL
               )"""
        )
        conn.execute(
            "INSERT OR IGNORE INTO settings VALUES (?, ?)",
            ("service_overdue_days", DEFAULT_SETTINGS["service_overdue_days"]),
        )
        conn.execute("PRAGMA user_version = 8")


def _upgrade_to_version_7():
    """AMC periods and the schedule of service visits."""
    with connect() as conn:
        if conn.execute("PRAGMA user_version").fetchone()[0] >= 7:
            return
        _backup(conn, 7)
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("PRAGMA user_version").fetchone()[0] >= 7:
            return
        existing = {row["name"] for row in conn.execute("PRAGMA table_info(amc)")}
        for column, kind in [
            ("quotation_id", "INTEGER REFERENCES quotations(id)"),
            ("enquiry_id", "INTEGER REFERENCES enquiries(id)"),
            ("period_no", "INTEGER NOT NULL DEFAULT 1"),
            ("kind", "TEXT NOT NULL DEFAULT 'Free'"),       # Free, or a Paid renewal
            ("fee_basis", "TEXT"),                          # Per visit or Yearly
            ("fee_amount", "REAL"),
            ("interval_months", "INTEGER"),
        ]:
            if column not in existing:
                conn.execute(f"ALTER TABLE amc ADD COLUMN {column} {kind}")
        # A project may now have several periods (the free one, then renewals)
        conn.execute("DROP INDEX IF EXISTS one_amc_per_project")
        conn.execute("CREATE UNIQUE INDEX one_amc_period ON amc (project_id, period_no)")
        conn.execute(
            """CREATE TABLE amc_visits (
                   id             INTEGER PRIMARY KEY AUTOINCREMENT,
                   amc_id         INTEGER NOT NULL REFERENCES amc(id),
                   visit_no       INTEGER NOT NULL,
                   due_date       TEXT NOT NULL,
                   status         TEXT NOT NULL DEFAULT 'Scheduled',
                   charge         TEXT NOT NULL DEFAULT 'Free',
                   amount         REAL NOT NULL DEFAULT 0,
                   payment_status TEXT,              -- Pending or Received, paid visits only
                   received_date  TEXT,
                   completed_date TEXT,
                   technician     TEXT,
                   report_notes   TEXT,
                   UNIQUE (amc_id, visit_no)
               )"""
        )
        for key in ["amc_interval_months", "amc_free_years"]:
            conn.execute(
                "INSERT OR IGNORE INTO settings VALUES (?, ?)", (key, DEFAULT_SETTINGS[key])
            )
        interval = int(read_setting(conn, "amc_interval_months"))
        for amc in conn.execute("SELECT * FROM amc").fetchall():
            conn.execute(
                """UPDATE amc SET interval_months = ?,
                       quotation_id = (SELECT quotation_id FROM projects WHERE id = amc.project_id),
                       enquiry_id = (SELECT enquiry_id FROM projects WHERE id = amc.project_id)
                   WHERE id = ?""",
                (interval, amc["id"]),
            )
            add_visits(conn, amc["id"], date.fromisoformat(amc["start_date"]),
                       date.fromisoformat(amc["end_date"]), interval)
        conn.execute("PRAGMA user_version = 7")


def get_theme():
    """The saved screen mode: 'light' (the default) or 'night'."""
    with connect() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = 'theme_mode'").fetchone()
    return "night" if row and row[0] == "night" else "light"


def save_theme(mode):
    if mode not in ("light", "night"):
        return
    with connect() as conn:
        conn.execute(
            """INSERT INTO settings (key, value) VALUES ('theme_mode', ?)
               ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
            (mode,))


def read_setting(conn, key):
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row[0] if row else DEFAULT_SETTINGS[key]


def add_months(day, months):
    """Same day some months later; 31 August + 6 months is the end of February."""
    year, month = divmod(day.month - 1 + months, 12)
    year, month = day.year + year, month + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def visit_dates(start, end, interval):
    """One date every 'interval' months after the start, up to and including the end."""
    dates, n = [], 1
    while add_months(start, interval * n) <= end:
        dates.append(add_months(start, interval * n))
        n += 1
    return dates


def add_visits(conn, amc_id, start, end, interval, amounts=None):
    """Create the whole schedule. With 'amounts' the visits are Paid, otherwise Free."""
    for number, due in enumerate(visit_dates(start, end, interval), start=1):
        amount = amounts[number - 1] if amounts else 0
        conn.execute(
            """INSERT INTO amc_visits (amc_id, visit_no, due_date, charge, amount, payment_status)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (amc_id, number, due.isoformat(), "Paid" if amounts else "Free", amount,
             "Pending" if amounts else None),
        )
    refresh_amc(conn, amc_id)


def refresh_amc(conn, amc_id):
    """Keep 'last service' and 'next service due' in step with the visits."""
    conn.execute(
        """UPDATE amc SET
               last_service = (SELECT max(completed_date) FROM amc_visits
                               WHERE amc_id = amc.id AND status = 'Completed'),
               next_service_due = (SELECT min(due_date) FROM amc_visits
                                   WHERE amc_id = amc.id AND status = 'Scheduled')
           WHERE id = ?""",
        (amc_id,),
    )


def create_amc(conn, project_id, start):
    """The free AMC that starts when a project is handed over. Returns its number."""
    years = int(read_setting(conn, "amc_free_years"))
    interval = int(read_setting(conn, "amc_interval_months"))
    return insert_amc(conn, project_id, start, add_months(start, 12 * years), interval)


def insert_amc(conn, project_id, start, end, interval, period_no=1, kind="Free",
               basis=None, fee=None, amounts=None):
    project = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    cursor = conn.execute(
        """INSERT INTO amc (project_id, quotation_id, enquiry_id, start_date, end_date, status,
               period_no, kind, fee_basis, fee_amount, interval_months, created_on)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (project_id, project["quotation_id"], project["enquiry_id"], start.isoformat(),
         end.isoformat(), "Expired" if end < date.today() else "Active", period_no, kind,
         basis, fee, interval, date.today().isoformat()),
    )
    code = f"AMC-{cursor.lastrowid:03d}"
    conn.execute("UPDATE amc SET code = ? WHERE id = ?", (code, cursor.lastrowid))
    add_visits(conn, cursor.lastrowid, start, end, interval, amounts)
    return code


def expire_amcs():
    """An AMC is Expired once its end date has passed."""
    with connect() as conn:
        conn.execute(
            "UPDATE amc SET status = 'Expired' WHERE status = 'Active' AND end_date < ?",
            (date.today().isoformat(),),
        )


def _upgrade_to_version_6():
    """Site visit date, rejection reasons, and no more projects without a quotation."""
    with connect() as conn:
        if conn.execute("PRAGMA user_version").fetchone()[0] >= 6:
            return
        _backup(conn, 6)
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("PRAGMA user_version").fetchone()[0] >= 6:
            return
        for table, column in [("enquiries", "site_visit_date"), ("quotations", "rejection_reason")]:
            if column not in {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT")
        # "Won" is no longer a status. Move any such enquiry on, and leave a note saying so.
        for row in conn.execute("SELECT id FROM enquiries WHERE status = 'Won'").fetchall():
            has = {
                table: conn.execute(
                    f"SELECT 1 FROM {table} WHERE enquiry_id = ?", (row["id"],)
                ).fetchone()
                for table in ("projects", "quotations")
            }
            new = "Confirmed" if has["projects"] else "Quoted" if has["quotations"] else "Contacted"
            conn.execute("UPDATE enquiries SET status = ? WHERE id = ?", (new, row["id"]))
            conn.execute(
                """INSERT INTO enquiry_notes (enquiry_id, note, staff_name, created_at)
                   VALUES (?, ?, 'System', ?)""",
                (row["id"], f"Status was 'Won' before the update. Now '{new}'.",
                 datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
            )
        # Old projects stay as they are; only NEW ones must come from a quotation
        conn.execute(
            """CREATE TRIGGER projects_need_quotation BEFORE INSERT ON projects
               WHEN NEW.quotation_id IS NULL
               BEGIN SELECT RAISE(ABORT, 'A project needs a confirmed quotation'); END"""
        )
        conn.execute("PRAGMA user_version = 6")


# The project pipeline, in order
STAGES = [
    "Order confirmed", "Material procurement", "Material delivered", "Installation",
    "KSEB approval", "Commissioning", "Handover",
]


def _upgrade_to_version_5():
    """Add the project pipeline: stages, payments, costs and notes. Only adds."""
    with connect() as conn:
        if conn.execute("PRAGMA user_version").fetchone()[0] >= 5:
            return
        _backup(conn, 5)
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("PRAGMA user_version").fetchone()[0] >= 5:
            return
        existing = {row["name"] for row in conn.execute("PRAGMA table_info(projects)")}
        for column, kind in [
            ("stage_since", "TEXT"), ("site_manager", "TEXT"), ("completed_date", "TEXT"),
            ("pay_advance", "REAL"), ("pay_delivery", "REAL"), ("pay_commission", "REAL"),
        ]:
            if column not in existing:
                conn.execute(f"ALTER TABLE projects ADD COLUMN {column} {kind}")
        conn.execute(
            """CREATE TABLE stage_history (
                   id         INTEGER PRIMARY KEY AUTOINCREMENT,
                   project_id INTEGER NOT NULL REFERENCES projects(id),
                   from_stage TEXT,
                   to_stage   TEXT NOT NULL,
                   moved_on   TEXT NOT NULL,
                   staff_name TEXT NOT NULL,
                   reason     TEXT,
                   override   INTEGER NOT NULL DEFAULT 0
               )"""
        )
        conn.execute(
            """CREATE TABLE payments (
                   id            INTEGER PRIMARY KEY AUTOINCREMENT,
                   project_id    INTEGER NOT NULL REFERENCES projects(id),
                   milestone     TEXT NOT NULL,
                   amount        REAL NOT NULL CHECK (amount > 0),
                   received_date TEXT NOT NULL,
                   staff_name    TEXT NOT NULL,
                   remark        TEXT,
                   cancelled     TEXT              -- who cancelled it and why
               )"""
        )
        conn.execute(
            """CREATE TABLE project_costs (
                   id          INTEGER PRIMARY KEY AUTOINCREMENT,
                   project_id  INTEGER NOT NULL REFERENCES projects(id),
                   cost_date   TEXT NOT NULL,
                   description TEXT NOT NULL,
                   amount      REAL NOT NULL CHECK (amount > 0),
                   category    TEXT NOT NULL,
                   cancelled   TEXT
               )"""
        )
        conn.execute(
            """CREATE TABLE project_notes (
                   id         INTEGER PRIMARY KEY AUTOINCREMENT,
                   project_id INTEGER NOT NULL REFERENCES projects(id),
                   note       TEXT NOT NULL,
                   staff_name TEXT NOT NULL,
                   created_at TEXT NOT NULL
               )"""
        )
        conn.execute("CREATE UNIQUE INDEX one_amc_per_project ON amc (project_id)")
        for key in ["stage_days_limit", "payment_grace_days"]:
            conn.execute(
                "INSERT OR IGNORE INTO settings VALUES (?, ?)", (key, DEFAULT_SETTINGS[key])
            )
        for row in conn.execute("SELECT id FROM projects").fetchall():
            start_project(conn, row["id"])
        conn.execute("PRAGMA user_version = 5")


def start_project(conn, project_id):
    """Put a new project at the first stage, with its payment split."""
    project = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    conn.execute(
        "UPDATE projects SET stage = ?, stage_since = ? WHERE id = ?",
        (STAGES[0], project["created_on"], project_id),
    )
    conn.execute(
        """INSERT INTO stage_history (project_id, to_stage, moved_on, staff_name)
           VALUES (?, ?, ?, 'System')""",
        (project_id, STAGES[0], project["created_on"]),
    )
    set_payment_split(conn, project_id)


def set_payment_split(conn, project_id):
    """Copy the split from the project's quotation, or else use the Settings default."""
    project = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    keys = ["pay_advance", "pay_delivery", "pay_commission"]
    quotation = conn.execute(
        "SELECT * FROM quotations WHERE id = ?", (project["quotation_id"],)
    ).fetchone()
    if quotation:
        split = [quotation[k] for k in keys]
    else:
        saved = dict(conn.execute("SELECT key, value FROM settings").fetchall())
        split = [float(saved.get(k, DEFAULT_SETTINGS[k])) for k in keys]
    conn.execute(
        "UPDATE projects SET pay_advance = ?, pay_delivery = ?, pay_commission = ? WHERE id = ?",
        (*split, project_id),
    )
    refresh_money(conn, project_id)


def refresh_money(conn, project_id):
    """Recalculate the totals kept on the project from its payments and costs."""
    conn.execute(
        """UPDATE projects SET
               advance = round(order_value * pay_advance / 100.0, 2),
               balance = round(order_value - coalesce((
                   SELECT sum(amount) FROM payments
                   WHERE project_id = projects.id AND cancelled IS NULL), 0), 2),
               actual_cost = round(coalesce((
                   SELECT sum(amount) FROM project_costs
                   WHERE project_id = projects.id AND cancelled IS NULL), 0), 2)
           WHERE id = ?""",
        (project_id,),
    )


# New columns on the quotations table (version 4). The old "items" column holds
# the bill of quantity and "total" holds the grand total.
QUOTATION_COLUMNS_V4 = {
    "quo_seq": "INTEGER", "version": "INTEGER NOT NULL DEFAULT 1", "option_letter": "TEXT",
    "ref_no": "TEXT", "ref_fy": "TEXT", "ref_seq": "INTEGER", "quote_date": "TEXT",
    "validity_days": "INTEGER", "system_type": "TEXT", "kw": "REAL", "site": "TEXT",
    "customer": "TEXT", "phone": "TEXT", "consumer_no": "TEXT", "prepared_by": "TEXT",
    "approved_by": "TEXT", "contact_person": "TEXT", "handled_by": "TEXT",
    "units_month": "REAL", "area_sqft": "REAL", "gen_day": "REAL", "module_type": "TEXT",
    "tilt_angle": "TEXT", "inverter_warranty": "TEXT", "system_warranty": "TEXT",
    "module_warranty_1": "TEXT", "module_warranty_2": "TEXT", "package_price": "REAL",
    "scope_items": "TEXT", "pay_advance": "REAL", "pay_delivery": "REAL",
    "pay_commission": "REAL", "terms": "TEXT", "scope_text": "TEXT",
    "completion_text": "TEXT", "warranty_text": "TEXT",
}

# Starting values for the Settings page. Company and bank details are made up.
DEFAULT_SETTINGS = {
    "company_name": "Demo Solar LLC",
    "company_address": "Dummy Road, Dummy Town - 000000",
    "company_phone": "9000000000",
    "company_phone2": "0000 000000",
    "company_email": "info@dummy.example",
    "template_file": "",         # an uploaded proposal template; empty = the original
    "units_per_kw": "120",       # units per month for each kW
    "area_per_kw": "100",        # square feet needed for each kW
    "gen_per_kw": "4",           # units generated per day for each kW
    "panel_watts": "540",
    "bank_account_type": "Current Account",
    "bank_account_name": "DEMO SOLAR LLC",
    "bank_name": "Dummy Bank, Dummy Branch",
    "bank_account_no": "00 00 00 00 00 00 000",
    "bank_ifsc": "DUMM0000000",
    "signatory": "DUMMY MANAGER",
    "signatory_title": "Project Manager",
    "signatory_phone": "9000000000",
    "contact_person": "Mr. Dummy Manager (Project Manager) : 9000000000",
    "prepared_by": "Dummy Estimator",
    "prepared_title": "Project Estimator/Designer",
    "approved_by": "Dummy Engineer (Electrical Eng/Co.)",
    "approved_title": "Chief Technical Officer",
    "ref_prefix": "DSPP",
    "ref_first_number": "1",
    "validity_days": "30",
    "module_type": "HALFCUT MONOPERC",
    "tilt_angle": "11",
    "inverter_warranty": "10 years by manufacturer",
    "system_warranty": "5 Years by SolarFlow",
    "module_warranty_1": "90% at the end of 10 years and",
    "module_warranty_2": "80% at the end of 25 years as per Brand",
    "pay_advance": "40",
    "pay_delivery": "50",
    "pay_commission": "10",
    "terms": "\n".join([
        "All rates include taxes.",
        "Utility charges may vary with site conditions.",
        "A normal flat roof is assumed. Special structures are charged extra.",
        "Cable runs longer than the quoted length are charged extra.",
        "The customer provides site access, water and electricity during the work.",
    ]),
    "scope_text": "Design, supply, installation, testing and commissioning of a rooftop "
                  "solar PV power plant.",
    "completion_text": "Work is completed after order confirmation and the advance payment, "
                       "on a schedule agreed with the customer.",
    "warranty_text": "The system has a 5 year warranty from the date of delivery.\n"
                     "Components carry the warranty given by their manufacturer.",
    "scope_defaults": '[{"name": "KSEB Deposit", "amount": 1000}, '
                      '{"name": "Additional structure", "amount": 0}]',
    "logo": "",
    "payment_qr": "",
    "stage_days_limit": "15",    # warn when a project stays longer in one stage
    "payment_grace_days": "7",   # days after falling due before a payment is "overdue"
    "amc_interval_months": "3",  # one service visit this often
    "amc_free_years": "5",       # length of the free AMC after handover
    "service_overdue_days": "7",  # a ticket open longer than this is "overdue"
}

# item, make/model, quantity, remark. {kw} and {panels} are filled in automatically.
DEFAULT_ITEMS = [
    ("Solar PV module", "Demo Panel Co 540 W", "{panels}", ""),
    ("{kw} kw solar inverter with online monitoring", "Demo Inverter Co", "1", ""),
    ("Solar DCDB", "Any certified make", "1", "With surge protection"),
    ("Solar ACDB", "Any certified make", "1", "With surge protection"),
    ("Earthing", "Standard earthing kit", "3", ""),
    ("Solar energy meter", "Any certified make", "1", ""),
    ("Lightning arrestor", "Standard", "1 set", ""),
    ("Solar DC cables", "Demo Cable Co", "As required", ""),
    ("Down conductor", "Insulated", "As required", ""),
    ("Cable connectors", "Any certified make", "6 Pair", ""),
    ("Solar mounting structure", "Galvanised steel", "As required", ""),
    ("Other miscellaneous items", "", "As required", ""),
]


def _upgrade_to_version_4():
    """Add everything the Quotation module needs. Only adds, never removes."""
    with connect() as conn:
        if conn.execute("PRAGMA user_version").fetchone()[0] >= 4:
            return
        _backup(conn, 4)
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("PRAGMA user_version").fetchone()[0] >= 4:
            return
        existing = {row["name"] for row in conn.execute("PRAGMA table_info(quotations)")}
        for column, kind in QUOTATION_COLUMNS_V4.items():
            if column not in existing:
                conn.execute(f"ALTER TABLE quotations ADD COLUMN {column} {kind}")
        conn.execute("CREATE UNIQUE INDEX quotation_version ON quotations (quo_seq, version)")
        # The database itself refuses a second confirmed quotation for one enquiry
        conn.execute(
            """CREATE UNIQUE INDEX one_confirmed_quotation ON quotations (enquiry_id)
               WHERE status = 'Confirmed'"""
        )
        conn.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        conn.executemany("INSERT INTO settings VALUES (?, ?)", DEFAULT_SETTINGS.items())
        conn.execute(
            """CREATE TABLE default_items (
                   id          INTEGER PRIMARY KEY AUTOINCREMENT,
                   system_type TEXT NOT NULL DEFAULT 'All',
                   item        TEXT NOT NULL,
                   make        TEXT,
                   qty         TEXT,
                   remark      TEXT
               )"""
        )
        conn.executemany(
            "INSERT INTO default_items (item, make, qty, remark) VALUES (?, ?, ?, ?)",
            DEFAULT_ITEMS,
        )
        conn.execute("PRAGMA user_version = 4")


def _upgrade_to_version_3():
    """Add follow-ups, and let a project be created straight from an enquiry."""
    with connect() as conn:
        if conn.execute("PRAGMA user_version").fetchone()[0] >= 3:
            return
        _backup(conn, 3)
        # Must be off while the projects table is rebuilt; checked again before saving
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("PRAGMA user_version").fetchone()[0] >= 3:
            return
        existing = {row["name"] for row in conn.execute("PRAGMA table_info(enquiries)")}
        for column in FOLLOW_UP_COLUMNS:
            if column not in existing:
                conn.execute(f"ALTER TABLE enquiries ADD COLUMN {column} TEXT")

        # SQLite cannot relax "quotation_id is compulsory" in place,
        # so make a new table, copy every old row into it, then swap the names.
        old_columns = ", ".join(r["name"] for r in conn.execute("PRAGMA table_info(projects)"))
        last_number = conn.execute(
            "SELECT seq FROM sqlite_sequence WHERE name = 'projects'"
        ).fetchone()
        conn.execute(
            """CREATE TABLE projects_new (
                   id           INTEGER PRIMARY KEY AUTOINCREMENT,
                   code         TEXT UNIQUE,                    -- PRJ-001
                   quotation_id INTEGER REFERENCES quotations(id),
                   order_value  REAL NOT NULL DEFAULT 0,
                   advance      REAL NOT NULL DEFAULT 0,
                   budget       REAL NOT NULL DEFAULT 0,
                   stage        TEXT,
                   actual_cost  REAL NOT NULL DEFAULT 0,
                   balance      REAL NOT NULL DEFAULT 0,
                   created_on   TEXT NOT NULL,
                   enquiry_id   INTEGER UNIQUE REFERENCES enquiries(id),  -- one per enquiry
                   customer     TEXT,
                   phone        TEXT,
                   site         TEXT,
                   kw           REAL,
                   care_of      TEXT,
                   handled_by   TEXT
               )"""
        )
        conn.execute(
            f"INSERT INTO projects_new ({old_columns}) SELECT {old_columns} FROM projects"
        )
        conn.execute("DROP TABLE projects")
        conn.execute("ALTER TABLE projects_new RENAME TO projects")
        if last_number:  # never reuse an old project number
            conn.execute("DELETE FROM sqlite_sequence WHERE name = 'projects'")
            conn.execute(
                "INSERT INTO sqlite_sequence (name, seq) VALUES ('projects', ?)", (last_number[0],)
            )
        if conn.execute("PRAGMA foreign_key_check").fetchone():
            raise RuntimeError("Database upgrade stopped: some linked records do not match.")
        conn.execute("PRAGMA user_version = 3")


def _upgrade_to_version_2():
    """Add the new columns and the notes table. Only adds things, never removes."""
    with connect() as conn:
        if conn.execute("PRAGMA user_version").fetchone()[0] >= 2:
            return
        _backup(conn, 2)
        conn.execute("BEGIN IMMEDIATE")  # all of the changes happen, or none of them
        existing = {row["name"] for row in conn.execute("PRAGMA table_info(enquiries)")}
        for column in NEW_ENQUIRY_COLUMNS:
            if column not in existing:
                conn.execute(f"ALTER TABLE enquiries ADD COLUMN {column} TEXT")
        conn.execute(
            """CREATE TABLE IF NOT EXISTS enquiry_notes (
                   id          INTEGER PRIMARY KEY AUTOINCREMENT,
                   enquiry_id  INTEGER NOT NULL REFERENCES enquiries(id),
                   note        TEXT NOT NULL,
                   staff_name  TEXT NOT NULL,
                   created_at  TEXT NOT NULL
               )"""
        )
        conn.execute("PRAGMA user_version = 2")


def _backup(conn, version):
    """Keep a copy of the database as it was before an upgrade."""
    backup_before(conn, f"v{version}")


def backup_before(conn, what):
    """Keep a copy of the database in the backups folder."""
    folder = Path(DB_PATH).parent / "backups"
    folder.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    copy = sqlite3.connect(folder / f"solarflow-before-{what}-{stamp}.db")
    try:
        conn.backup(copy)
    finally:
        copy.close()


def _insert_enquiry(conn, customer, phone, site, kw, source, status="New", lost_reason=None):
    cursor = conn.execute(
        """INSERT INTO enquiries
           (customer, phone, site, kw, source, status, lost_reason, created_on)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (customer, phone, site, kw, source, status, lost_reason, date.today().isoformat()),
    )
    code = f"ENQ-{cursor.lastrowid:03d}"
    conn.execute("UPDATE enquiries SET code = ? WHERE id = ?", (code, cursor.lastrowid))
    return code


def check_enquiry(fields):
    """Tidy up what was typed, and complain if something is wrong."""
    clean = {}
    for column in EDITABLE_COLUMNS:
        value = fields.get(column)
        if isinstance(value, date):
            value = value.isoformat()
        if isinstance(value, str):
            value = value.strip() or None
        clean[column] = value
    if not clean["customer"]:
        raise ValueError("Please type the customer name.")
    if str(clean["care_of"] or "").startswith("➕"):
        raise ValueError("Care of: press 'Save new contact' first, or choose someone.")
    phone = clean["phone"] or ""
    if len(_digits(phone)) < 10 or any(ch not in "0123456789+-() " for ch in phone):
        raise ValueError("Please type a phone number with at least 10 digits.")
    if not clean["kw"] or clean["kw"] <= 0:
        raise ValueError("kW must be more than 0.")
    email = clean["email"]
    if email:
        name, at, domain = email.partition("@")
        if not (name and at and "." in domain.strip(".")) or " " in email or "@" in domain:
            raise ValueError("Please check the email address, or leave it empty.")
    return clean


def _digits(phone):
    return "".join(ch for ch in (phone or "") if ch in "0123456789")


def phone_key(phone):
    """The last 10 digits, so +91 90000 00001 and 9000000001 count as the same."""
    return _digits(phone)[-10:]


def find_by_phone(phone, ignore_id=None):
    """Return other enquiries that already use this phone number."""
    key = phone_key(phone)
    return [
        r for r in get_enquiries() if r["id"] != ignore_id and phone_key(r["phone"]) == key
    ]


def _save_fields(conn, enquiry_id, clean):
    # Column names come from our own fixed list; typed values are passed separately
    assignments = ", ".join(f"{column} = ?" for column in EDITABLE_COLUMNS)
    conn.execute(
        f"UPDATE enquiries SET {assignments} WHERE id = ?",
        [clean[column] for column in EDITABLE_COLUMNS] + [enquiry_id],
    )


def add_enquiry(fields):
    """Save a new enquiry and return its ID, such as ENQ-005."""
    clean = check_enquiry(fields)
    with connect() as conn:
        code = _insert_enquiry(
            conn, clean["customer"], clean["phone"], clean["site"], clean["kw"], clean["source"]
        )
        new_id = conn.execute("SELECT id FROM enquiries WHERE code = ?", (code,)).fetchone()[0]
        _save_fields(conn, new_id, clean)
        return code


def update_enquiry(enquiry_id, fields):
    """Save changes to the details of an enquiry. The status is changed separately."""
    clean = check_enquiry(fields)
    with connect() as conn:
        row = _check_unlocked(conn, enquiry_id)
        if row["status"] == "Site Visit" and row["site_visit_date"] and not clean["site_visit_date"]:
            raise ValueError("The site visit date cannot be empty while the status is Site Visit.")
        _save_fields(conn, enquiry_id, clean)


def _check_unlocked(conn, enquiry_id):
    """Return the enquiry, but refuse if it is locked (Confirmed or Lost)."""
    # Holding the write lock means nobody can lock it between this check and our save
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")
    row = conn.execute("SELECT * FROM enquiries WHERE id = ?", (enquiry_id,)).fetchone()
    if row is None:
        raise ValueError("This enquiry was not found.")
    if row["status"] in LOCKED_STATUSES:
        raise ValueError(
            f"{row['code']} is {row['status']} and locked. Only notes can be added."
        )
    return row


def get_projects():
    """Return projects, newest first, with their enquiry and quotation numbers."""
    with connect() as conn:
        rows = conn.execute(
            """SELECT p.*, e.code AS enquiry_code, q.code AS quotation_code,
                      q.package_price AS quoted_price, a.code AS amc_code,
                      a.start_date AS amc_start, a.end_date AS amc_end,
                      a.next_service_due AS amc_next_service,
                      (SELECT group_concat(code, ', ') FROM (
                           SELECT code FROM service_tickets WHERE project_id = p.id ORDER BY id
                       )) AS ticket_codes
               FROM projects p
               LEFT JOIN enquiries e ON e.id = p.enquiry_id
               LEFT JOIN quotations q ON q.id = p.quotation_id
               LEFT JOIN amc a ON a.id = (   -- the newest AMC period only
                   SELECT id FROM amc WHERE project_id = p.id ORDER BY period_no DESC LIMIT 1)
               ORDER BY p.id DESC"""
        )
        return [dict(row) for row in rows]


def add_note(enquiry_id, note, staff_name):
    """Add one note to the history. Old notes are never changed."""
    note, staff_name = note.strip(), staff_name.strip()
    if not note:
        raise ValueError("Please type the note.")
    if not staff_name:
        raise ValueError("Please choose your name (staff name).")
    with connect() as conn:
        conn.execute(
            """INSERT INTO enquiry_notes (enquiry_id, note, staff_name, created_at)
               VALUES (?, ?, ?, ?)""",
            (enquiry_id, note, staff_name, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        )


def get_notes(enquiry_id):
    """Return the notes of one enquiry, newest first."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM enquiry_notes WHERE enquiry_id = ? ORDER BY id DESC", (enquiry_id,)
        )
        return [dict(row) for row in rows]


def get_enquiries(search="", status="All", handled_by="All", source="All",
                  date_from=None, date_to=None):
    """Return enquiries, newest first, matching the search words and filters."""
    sql = """SELECT * FROM (
                 SELECT e.*, p.code AS project_code,
                        p.quotation_id AS project_quotation_id,
                        (SELECT group_concat(code, ', ')
                         FROM (SELECT code FROM quotations
                               WHERE enquiry_id = e.id ORDER BY quo_seq, version)
                        ) AS quotation_codes
                 FROM enquiries e LEFT JOIN projects p ON p.enquiry_id = e.id
             ) WHERE 1 = 1"""
    values = []
    search = search.strip()
    if search:
        # instr() finds the typed text as it is, so % and _ are not treated specially
        columns = ["code", "customer", "phone", "site", "site_area", "email", "address",
                   "care_of", "handled_by", "recorded_by", "project_code",
                   "quotation_codes"]
        sql += " AND (" + " OR ".join(
            f"instr(lower(coalesce({c}, '')), lower(?)) > 0" for c in columns
        ) + ")"
        values += [search] * len(columns)
    if status != "All":
        sql += " AND status = ?"
        values.append(status)
    if handled_by != "All":
        # ignoring case and spaces, so old typed spellings are found too
        sql += " AND lower(replace(handled_by, ' ', '')) = ?"
        values.append("".join(handled_by.split()).lower())
    if source != "All":
        sql += " AND source = ?"
        values.append(source)
    if date_from:
        sql += " AND created_on >= ?"
        values.append(date_from.isoformat())
    if date_to:
        sql += " AND created_on <= ?"
        values.append(date_to.isoformat())
    sql += " ORDER BY id DESC"
    with connect() as conn:
        return [dict(row) for row in conn.execute(sql, values)]


def get_staff_names():
    """Names used in 'Handled by', without repeats such as 'asha' and 'Asha'."""
    names = {}
    for row in get_enquiries():
        if row["handled_by"]:
            names.setdefault(row["handled_by"].lower(), row["handled_by"])
    return sorted(names.values(), key=str.lower)


def get_follow_ups():
    """Open enquiries whose follow-up is due today, and those that are overdue."""
    today = date.today().isoformat()
    waiting = sorted(
        (r for r in get_enquiries()
         if r["follow_up_date"] and r["status"] not in ("Confirmed", "Lost")),
        key=lambda r: (r["follow_up_date"], r["id"]),
    )
    due_today = [r for r in waiting if r["follow_up_date"] == today]
    overdue = [r for r in waiting if r["follow_up_date"] < today]
    return due_today, overdue


def get_summary():
    """Numbers for the cards at the top of the Enquiry page."""
    rows = get_enquiries()
    month = date.today().strftime("%Y-%m")
    confirmed = sum(r["status"] == "Confirmed" for r in rows)
    return {
        "this_month": sum(r["created_on"].startswith(month) for r in rows),
        "confirmed": confirmed,
        "lost": sum(r["status"] == "Lost" for r in rows),
        "conversion": 100 * confirmed / len(rows) if rows else 0.0,
    }


def update_enquiry_status(enquiry_id, new_status, lost_reason="", site_visit_date=None):
    """Change the status. Site Visit needs a date; Lost needs a reason and locks."""
    reason = (lost_reason or "").strip()
    with connect() as conn:
        row = _check_unlocked(conn, enquiry_id)
        if new_status == "Quoted" and row["status"] == "Quoted":
            return
        if new_status not in MANUAL_STATUSES:
            raise ValueError(f"'{new_status}' is set automatically by quotations.")
        if new_status == "Site Visit":
            if not site_visit_date:
                raise ValueError("Please choose the site visit date.")
            conn.execute(
                "UPDATE enquiries SET site_visit_date = ? WHERE id = ?",
                (site_visit_date.isoformat(), enquiry_id),
            )
        if new_status != "Lost":
            reason = None
        elif not reason:
            raise ValueError("Please type the reason why this enquiry was lost.")
        else:
            reject_open_quotations(conn, enquiry_id, reason)
        _save_status(conn, enquiry_id, new_status, reason)


def reject_open_quotations(conn, enquiry_id, reason, keep_id=0):
    conn.execute(
        """UPDATE quotations SET status = 'Rejected', rejection_reason = ?
           WHERE enquiry_id = ? AND id != ? AND status IN ('Draft', 'Sent')""",
        (reason, enquiry_id, keep_id),
    )


def _save_status(conn, enquiry_id, status, reason):
    conn.execute(
        "UPDATE enquiries SET status = ?, lost_reason = ? WHERE id = ?",
        (status, reason, enquiry_id),
    )
