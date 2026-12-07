"""The Quotation page: list, edit, revise, PDF and confirm."""

import hashlib
from datetime import date

import pandas as pd
import streamlit as st

import database
import lists
import nav
import proposal
import quotation_data
import ui
from excel_export import to_excel
from people_widgets import staff_box
from proposal import money


def show():
    ui.header("Quotation", "Prices and proposals made from your enquiries.",
              ("➕ New from enquiry", ui.go_to), "quotation", ("menu", "Enquiry"))
    slot = st.empty()
    message = st.session_state.pop("message", None)
    if message:
        slot.success(message)

    show_summary_cards()
    show_banner()
    rows = show_filters()
    if rows is not None:
        show_table(rows)
        show_one_quotation(rows)
    nav.settings_links("quotation", nav.LISTS, nav.MATERIALS, nav.STAFF, nav.RULES, nav.COMPANY)


def show_summary_cards():
    summary = quotation_data.get_summary()
    counts = summary["counts"]
    ui.cards([
        ("Total quoted value", ui.rupees(summary["total_value"]),
         f"{sum(counts.values())} quotation(s)"),
        ("Confirmed value", ui.rupees(summary["confirmed_value"]),
         f"{counts['Confirmed']} Confirmed", "green"),
        ("Sent, waiting", counts["Sent"], f"{counts['Draft']} still Draft"),
        ("Rejected", counts["Rejected"], "Options A and B count separately"),
    ])
    st.caption(
        "Each quotation number is counted once (its confirmed version, or else its newest). "
        "Options A and B are counted separately."
    )


def show_banner():
    """Open quotations whose validity days have run out."""
    today = date.today()
    old = [
        q for q in quotation_data.get_quotations()
        if q["status"] in quotation_data.OPEN_STATUSES and q["enquiry_status"] != "Lost"
        and (today - date.fromisoformat(q["quote_date"])).days > (q["validity_days"] or 0)
    ]
    if old:
        ui.banner(
            "quotation", f"{len(old)} open quotation(s) are past their validity date.",
            f"Open {old[0]['code']}", show_this, (old[0]["id"], old[0]["code"]))


def show_this(quotation_id, code):
    # clear the filters so the quotation is certainly in the list
    st.session_state.update(
        q_search=code, q_status="All", q_customer="All", q_from=None, q_to=None,
        open_quotation=quotation_id)


def show_filters():
    """Return the matching quotations, or None when there is nothing to show."""
    everything = quotation_data.get_quotations()
    if not everything:
        st.info("No quotations yet. Open an enquiry and press 'Create quotation'.")
        return None

    customers = sorted({q["customer"] for q in everything}, key=str.lower)
    with st.container(key="filters_quotation"):
        search_box, status_box, customer_box = st.columns([2, 1, 1])
        search = search_box.text_input(
            "Search (number, reference, customer, phone, site, staff)", key="q_search")
        status = status_box.selectbox(
            "Status filter", ["All"] + quotation_data.QUOTATION_STATUSES, key="q_status")
        customer = customer_box.selectbox("Customer filter", ["All"] + customers, key="q_customer")
        from_box, to_box = st.columns(2)
        date_from = from_box.date_input("Dated from", value=None, format="DD/MM/YYYY", key="q_from")
        date_to = to_box.date_input("Dated to", value=None, format="DD/MM/YYYY", key="q_to")
    if date_from and date_to and date_from > date_to:
        st.warning("'Dated from' is after 'Dated to'. Please swap the dates.")
        return None

    rows = quotation_data.get_quotations(search, status, customer, date_from, date_to)
    if not rows:
        st.warning("No quotations match. Try a different search or filter.")
        return None
    return rows


def table_row(q):
    return {
        "Quotation": q["code"],
        "Reference": q["ref_no"],
        "Date": q["quote_date"],
        "Option": q["option_letter"],
        "Version": q["version"],
        "Customer": q["customer"],
        "kW": q["kw"],
        "System": q["system_type"],
        "Total (₹)": q["total"],
        "Status": q["status"],
        "Enquiry": q["enquiry_code"],
        "Project": q["project_code"] or "",
    }


def show_table(rows):
    table = [table_row(q) for q in rows]
    with ui.download_row():
        st.download_button(
            "⬇️ Download Excel",
            data=to_excel(table, "Quotations"),
            file_name=f"quotations-{date.today().isoformat()}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            on_click="ignore",
        )

    def cells(q):
        return [
            ui.esc(q["code"]), ui.esc(q["ref_no"]), ui.esc(ui.day(q["quote_date"])),
            ui.esc(q["customer"]), ui.esc(f"{q['kw'] or 0:g}"), ui.esc(q["system_type"]),
            ui.esc(f"{q['option_letter']} · v{q['version']}"), ui.esc(ui.rupees(q["total"])),
            ui.badge(q["status"]), ui.esc(q["enquiry_code"]), ui.esc(q["project_code"]),
        ]

    ui.pages("quotation", rows, "quotations",
             ["Quotation", "Reference", "Date", "Customer", "kW", "System", "Option",
              "Total (₹)", "Status", "Enquiry", "Project"], cells, numbers=["Total (₹)"])
    ui.grid(table, "All columns (sortable table)")


def show_one_quotation(rows):
    st.subheader("Open a quotation")
    by_id = {q["id"]: q for q in rows}
    # Set when you arrive here from an enquiry, or after "Revise"
    wanted = st.session_state.pop("open_quotation", None)
    if wanted in by_id:
        st.session_state["chosen_quotation"] = wanted
    chosen_id = st.selectbox(
        "Which quotation?",
        list(by_id),
        format_func=lambda i: f"{by_id[i]['code']} - {by_id[i]['customer']} "
                              f"(Option {by_id[i]['option_letter']})",
        key="chosen_quotation",
    )
    q = by_id[chosen_id]
    line = (f"{q['code']} | Ref. {q['ref_no']} | Version {q['version']} | "
            f"From enquiry {q['enquiry_code']}")
    ui.show_badges(f"<span>{ui.esc(line)}</span>", ui.badge(q["status"]))

    if q["status"] in ("Confirmed", "Rejected"):
        if q["status"] == "Confirmed":
            st.info(f"🔒 Confirmed. Project **{q['project_code']}**. It can no longer be changed.")
        else:
            st.info("🔒 Rejected. It can no longer be changed.")
            st.text(f"Reason: {q['rejection_reason'] or 'not recorded'}")
            show_revise(q)
        with st.expander("See details"):
            st.table([{"Field": k, "Value": ui.shown(k, v)} for k, v in table_row(q).items()])
            st.table(q["boq"])
        show_pdf(q)
        return

    if q["enquiry_status"] == "Lost":
        st.warning(f"Enquiry {q['enquiry_code']} is Lost, so this cannot be confirmed.")
    show_revise(q)

    fields, unsaved = show_editor(q)
    st.divider()
    if unsaved:
        st.warning("You have changes that are not saved. Save them before PDF or Confirm.")
    if st.button("💾 Save quotation", type="primary", key=f"save_{chosen_id}"):
        try:
            quotation_data.update_quotation(chosen_id, fields)
        except ValueError as problem:
            st.error(str(problem))
        else:
            st.session_state["message"] = f"{q['code']} saved."
            st.rerun()

    if not unsaved:
        show_pdf(q)
        show_confirm(q)
        show_reject(q)


def show_revise(q):
    """A new version can be made only while the enquiry is still open."""
    if q["enquiry_status"] in database.LOCKED_STATUSES:
        return
    if st.button("📄 Revise (copy as new version)", key=f"revise_{q['id']}"):
        try:
            new_id, code = quotation_data.revise_quotation(q["id"])
        except ValueError as problem:
            st.error(str(problem))
        else:
            st.session_state["open_quotation"] = new_id
            st.session_state["message"] = f"Created {code} as a copy of {q['code']}."
            st.rerun()


# ------------------------------------------------------------------ editor

def _load(p, q):
    """Copy the saved quotation into the boxes."""
    state = st.session_state
    for key in quotation_data.TEXT_FIELDS:
        state[f"{p}_{key}"] = q[key] or ""
    for key in quotation_data.NUMBER_FIELDS:
        state[f"{p}_{key}"] = float(q[key] or 0)
    state[f"{p}_system_type"] = q["system_type"]
    state[f"{p}_quote_date"] = date.fromisoformat(q["quote_date"])
    state[f"{p}_validity_days"] = int(q["validity_days"])
    state[f"{p}_status"] = q["status"]
    state[f"{p}_boq_base"] = q["boq"]
    state[f"{p}_boq_now"] = q["boq"]
    state[f"{p}_boq_round"] = 0
    state[f"{p}_basis"] = (q["system_type"], float(q["kw"]))
    state[f"{p}_boq_stale"] = False


def _set_boq(p, rows):
    st.session_state[f"{p}_boq_base"] = rows
    st.session_state[f"{p}_boq_now"] = rows
    st.session_state[f"{p}_boq_round"] += 1  # a new table, so old edits are forgotten
    st.session_state[f"{p}_boq_stale"] = False


def _size_changed(p):
    """kW or system type changed: recalculate, and refill the list if it was not edited."""
    state = st.session_state
    old_type, old_kw = state[f"{p}_basis"]
    new_type, new_kw = state[f"{p}_system_type"], state[f"{p}_kw"] or 0.0
    if new_kw != old_kw:
        for key, value in quotation_data.technical_values(new_kw).items():
            state[f"{p}_{key}"] = float(value)
    untouched = state[f"{p}_boq_now"] in ([], quotation_data.default_boq(old_type, old_kw))
    if untouched:
        _set_boq(p, quotation_data.default_boq(new_type, new_kw))
    else:
        # keep what you typed, and offer the button instead
        state[f"{p}_boq_base"] = state[f"{p}_boq_now"]
        state[f"{p}_boq_round"] += 1
        state[f"{p}_boq_stale"] = True
    state[f"{p}_basis"] = (new_type, new_kw)


def _records(frame):
    """Table rows as plain dictionaries, with empty cells as None."""
    return [
        {k: (None if pd.isna(v) else v) for k, v in row.items()}
        for row in frame.to_dict("records")
    ]


def show_editor(q):
    """Show every box. Returns (what is typed now, True if it differs from what is saved)."""
    # The key changes whenever the saved quotation changes, so boxes never go stale
    version = hashlib.md5(repr(sorted(q.items(), key=lambda i: i[0])).encode()).hexdigest()[:8]
    p = f"q{q['id']}_{version}"
    if f"{p}_customer" not in st.session_state:
        _load(p, q)
    state = st.session_state
    fields = {}

    def text(column, label, widget=st.text_input, **extra):
        fields[column] = widget(label, key=f"{p}_{column}", **extra)

    def person(column, label):
        fields[column] = staff_box(label, f"{p}_{column}", q[column])

    def number(column, label, **extra):
        fields[column] = st.number_input(label, min_value=0.0, key=f"{p}_{column}", **extra)

    details, technical, bill, commercial = st.tabs(
        ["1️⃣ Details", "2️⃣ Technical", "3️⃣ Bill of quantity", "4️⃣ Price, payment and terms"]
    )
    with details:
        left, right = st.columns(2)
        with left:
            text("customer", "Customer name *")
            text("phone", "Phone *")
            text("site", "Site location")
            text("consumer_no", "Consumer number (C#)")
            fields["system_type"] = st.selectbox(
                "System type",
                lists.options("system_type", q["system_type"], state.get(f"{p}_system_type")),
                key=f"{p}_system_type",
                on_change=_size_changed, args=(p,),
            )
            number("kw", "kW *", step=0.5, on_change=_size_changed, args=(p,))
            person("handled_by", "Handled by")
        with right:
            fields["quote_date"] = st.date_input("Date", format="DD/MM/YYYY", key=f"{p}_quote_date")
            text("option_letter", "Option (A, B ...)", max_chars=5)
            fields["status"] = st.selectbox(
                "Status", quotation_data.MANUAL_STATUSES, key=f"{p}_status"
            )
            fields["validity_days"] = st.number_input(
                "Validity (days)", min_value=1, max_value=365, step=1, key=f"{p}_validity_days"
            )
            person("prepared_by", "Prepared by")
            person("approved_by", "Approved by")
            person("contact_person", "Contact person")

    rules = quotation_data.get_settings()
    with technical:
        st.caption("These three are worked out from kW. You may type over them.")
        first, second, third = st.columns(3)
        with first:
            number("units_month", f"Units per month (kW x {rules['units_per_kw']})")
        with second:
            number("area_sqft", f"Area needed, sq ft (kW x {rules['area_per_kw']})")
        with third:
            number("gen_day", f"Generation per day, units (kW x {rules['gen_per_kw']})")
        left, right = st.columns(2)
        with left:
            text("module_type", "Module type")
            text("tilt_angle", "Tilt angle (degrees)")
            text("inverter_warranty", "Inverter warranty")
        with right:
            text("system_warranty", "System integration warranty")
            text("module_warranty_1", "Module performance warranty, line 1")
            text("module_warranty_2", "Module performance warranty, line 2")

    with bill:
        kw = fields["kw"] or 0.0
        st.caption(
            f"Panels for {kw:g} kW at {rules['panel_watts']} W each: "
            f"**{quotation_data.panel_count(kw)}**. "
            "Click a cell to change it. Use the last empty row to add an item. "
            "Tick rows and press Delete to remove them."
        )
        if state[f"{p}_boq_stale"]:
            st.warning("You changed kW or system type. Your edited list was kept as it is.")
        if st.button("🔁 Refill with default items (replaces this list)", key=f"{p}_refill"):
            _set_boq(p, quotation_data.default_boq(fields["system_type"], kw))
            st.rerun()
        base = pd.DataFrame(state[f"{p}_boq_base"], columns=quotation_data.BOQ_KEYS, dtype=object)
        brands = lists.options("brand", *[r.get("brand") for r in state[f"{p}_boq_base"]])
        base["brand"] = base["brand"].map(lambda b: b or None)
        frame = st.data_editor(
            base,
            num_rows="dynamic",
            hide_index=True,
            column_config={
                "item": st.column_config.TextColumn("Item", width="large"),
                "brand": st.column_config.SelectboxColumn("Brand", options=brands),
                "make": st.column_config.TextColumn("Make / model", width="medium"),
                "qty": st.column_config.TextColumn("Quantity", width="small"),
                "remark": st.column_config.TextColumn("Remark", width="medium"),
            },
            key=f"{p}_boq_{state[f'{p}_boq_round']}",
        )
        fields["boq"] = [
            r for r in ({k: (r[k] or "") for k in quotation_data.BOQ_KEYS} for r in _records(frame))
            if any(r.values())
        ]
        state[f"{p}_boq_now"] = fields["boq"]

    with commercial:
        number("package_price", "Package price (₹) *", step=1000.0)
        st.markdown("**Customer scope items**")
        scope_frame = pd.DataFrame(q["scope_items"], columns=["name", "amount"])
        scope_frame = scope_frame.astype({"name": object, "amount": float})
        edited = st.data_editor(
            scope_frame,
            num_rows="dynamic",
            hide_index=True,
            column_config={
                "name": st.column_config.TextColumn("Item", width="large"),
                "amount": st.column_config.NumberColumn("Amount (₹)", min_value=0.0),
            },
            key=f"{p}_scope",
        )
        fields["scope_items"] = [
            {"name": r["name"] or "", "amount": r["amount"] or 0.0}
            for r in _records(edited) if r["name"] or r["amount"]
        ]
        total = quotation_data.grand_total(fields["package_price"], fields["scope_items"])
        ui.cards([("Grand total", ui.rupees(total), "Package price plus customer scope items")])

        st.markdown("**Payment split (%)**")
        boxes = st.columns(3)
        labels = [("pay_advance", "Advance"), ("pay_delivery", "On delivery"),
                  ("pay_commission", "After commissioning")]
        for box, (column, label) in zip(boxes, labels):
            with box:
                number(column, f"{label} %", max_value=100.0, step=5.0)
        split = [fields[c] or 0.0 for c, _ in labels]
        for box, amount in zip(boxes, quotation_data.payment_amounts(total, *split)):
            box.write(f"₹{money(amount)}")
        try:
            quotation_data.check_split(*split)
            st.caption("✅ The split adds to 100%.")
        except ValueError as problem:
            st.error(str(problem))

        text("terms", "Terms (one per line)", st.text_area, height=200)
        text("scope_text", "Scope", st.text_area)
        text("completion_text", "Completion", st.text_area)
        text("warranty_text", "Warranty", st.text_area)

    return fields, _differs(fields, q)


def _differs(fields, q):
    for key in quotation_data.TEXT_FIELDS:
        if (fields[key] or "") != (q[key] or ""):
            return True
    for key in quotation_data.NUMBER_FIELDS:
        if fields[key] is None or float(fields[key]) != float(q[key] or 0):
            return True
    saved_boq = [{k: r.get(k, "") for k in quotation_data.BOQ_KEYS} for r in q["boq"]]
    return (
        fields["quote_date"] != date.fromisoformat(q["quote_date"])
        or fields["validity_days"] != q["validity_days"]
        or fields["status"] != q["status"]
        or fields["boq"] != saved_boq
        or fields["scope_items"] != q["scope_items"]
    )


# ------------------------------------------------------------------ PDF and confirm

def show_pdf(q):
    st.subheader("Proposal document")
    # A file made earlier is only offered while the quotation and settings are the same
    stamp = hashlib.md5(
        repr((q, {k: v for k, v in quotation_data.get_settings().items()
                  if k != "theme_mode"})).encode()
    ).hexdigest()
    if st.button("🖨️ Generate PDF", key=f"pdf_{q['id']}"):
        with st.spinner("Making your proposal. Word needs up to a minute..."):
            try:
                word = proposal.fill_word(q)
                try:
                    made = {"data": proposal.to_pdf(word), "kind": "pdf", "problem": None}
                except proposal.PdfNotAvailable as problem:
                    made = {"data": word, "kind": "docx", "problem": str(problem)}
            except Exception as problem:  # for example a damaged template
                st.error(f"Could not fill the template: {problem}")
                return
        st.session_state["document"] = {**made, "stamp": stamp}

    made = st.session_state.get("document")
    if not made or made["stamp"] != stamp:
        return
    if made["kind"] == "docx":
        st.warning(
            "The PDF could not be made, so here is the filled Word file instead. "
            "To get PDF, install **Microsoft Word** (desktop app) on this computer and open "
            f"it once. Details: {made['problem']}"
        )
    mime = {
        "pdf": "application/pdf",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    }
    st.download_button(
        f"⬇️ Download {made['kind'].upper()}",
        data=made["data"],
        file_name=proposal.file_name(q, made["kind"]),
        mime=mime[made["kind"]],
        on_click="ignore",
    )


def show_confirm(q):
    if q["enquiry_status"] == "Lost":
        return
    st.subheader("Customer's answer")
    if st.button("✅ Mark as Confirmed", key=f"confirm_{q['id']}"):
        st.session_state["confirming_quotation"] = q["id"]
    if st.session_state.get("confirming_quotation") != q["id"]:
        return

    others = quotation_data.other_open_quotations(q)
    st.warning(
        f"Confirm **{q['code']}** for ₹{money(q['total'])}? This creates the project (or links "
        "the one this enquiry already has), locks the quotation and enquiry, and has no undo."
    )
    label = "Yes, confirm"
    if others:
        names = ", ".join(f"{o['code']} (Option {o['option_letter']})" for o in others)
        st.write(f"These other open quotations will be marked **Rejected**: **{names}**")
        label = "Yes, confirm and reject the others"
    if st.button(label, type="primary", key=f"yes_{q['id']}"):
        try:
            code, linked = quotation_data.confirm_quotation(q["id"])
        except ValueError as problem:
            st.error(str(problem))
        else:
            st.session_state.pop("confirming_quotation", None)
            verb = "linked to existing project" if linked else "created project"
            st.session_state["message"] = f"{q['code']} is confirmed: {verb} {code}."
            st.rerun()
    if st.button("Cancel", key=f"cancel_{q['id']}"):
        st.session_state.pop("confirming_quotation", None)
        st.rerun()


def show_reject(q):
    """Ask for the reason, and say beforehand what happens to the enquiry."""
    if st.button("❌ Mark as Rejected", key=f"reject_{q['id']}"):
        st.session_state["rejecting_quotation"] = q["id"]
    if st.session_state.get("rejecting_quotation") != q["id"]:
        return

    reason = st.text_input("Why did the customer reject it? *", key=f"reject_why_{q['id']}")
    if quotation_data.rejection_loses_enquiry(q):
        st.warning(
            f"This is the only open quotation, so **{q['enquiry_code']}** will become **Lost** "
            "with this reason and be locked for good. If the customer wants a changed offer, "
            "press Cancel, then **Revise** first, and reject this one afterwards."
        )
    else:
        st.info(f"{q['code']} will be locked. The enquiry keeps its place.")
    if st.button("Yes, reject", type="primary", key=f"reject_yes_{q['id']}"):
        try:
            lost = quotation_data.reject_quotation(q["id"], reason)
        except ValueError as problem:
            st.error(str(problem))
        else:
            st.session_state.pop("rejecting_quotation", None)
            extra = f" {q['enquiry_code']} is now Lost." if lost else ""
            st.session_state["message"] = f"{q['code']} is Rejected.{extra}"
            st.rerun()
    if st.button("Cancel", key=f"reject_no_{q['id']}"):
        st.session_state.pop("rejecting_quotation", None)
        st.rerun()
