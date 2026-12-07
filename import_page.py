"""The screens for old projects: Settings → Data import, and 'Add old project'."""

import hashlib
from datetime import date

import streamlit as st

import import_data
import lists
import ui
from database import STAGES
from people_widgets import contact_box, staff_box

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
KINDS = {"Error": "red", "Warning": "amber", "Skipped": "grey"}


def show_tab():
    st.subheader("1. Get the blank template")
    st.download_button(
        "⬇️ Download blank template", data=import_data.template(),
        file_name="SolarFlow old projects import template.xlsx", mime=XLSX,
        on_click="ignore", key="import_template")
    show_last_result()
    st.subheader("2. Upload and check")
    number = st.session_state.get("import_round", 0)
    upload = st.file_uploader("Excel file (.xlsx)", type=["xlsx"], key=f"import_file_{number}")
    if upload:
        show_check(upload.name, upload.getvalue())
    st.divider()
    show_history()


def show_check(file_name, data):
    try:
        rows = import_data.read_file(data)
        results = import_data.check(rows)
    except ValueError as problem:
        st.error(str(problem))
        return
    counts = import_data.counts(results)
    ui.cards([
        ("Rows OK", counts["ok"], f"of {counts['total']} rows can be imported", "green"),
        ("Rows with errors", counts["errors"], "These are blocked",
         "red" if counts["errors"] else None),
        ("Rows with warnings", counts["warnings"], "Allowed, but please look"),
        ("Already there", counts["duplicates"], "Same old project no: skipped"),
    ])
    show_problems(results, "check")
    if not counts["ok"]:
        st.info("There is nothing to import from this file.")
        return
    st.subheader("3. Import")
    stamp = hashlib.md5(data).hexdigest()[:8]
    choice = st.radio(
        f"Past AMC visits ({counts['handover']} Handover row(s) get an AMC)",
        list(import_data.VISIT_CHOICES), format_func=import_data.VISIT_CHOICES.get,
        key=f"visit_choice_{stamp}")
    st.caption("Nothing has been saved yet.")
    if st.button(f"Import valid rows ({counts['ok']})", type="primary", key="import_rows"):
        try:
            with st.spinner("Importing..."):
                code, done = import_data.run_import(rows, file_name, choice)
        except ValueError as problem:
            st.error(str(problem))
            return
        st.session_state["import_result"] = {"code": code, "results": done}
        st.session_state["import_round"] = st.session_state.get("import_round", 0) + 1
        st.session_state["message"] = (
            f"Batch {code}: imported {import_data.counts(done)['ok']} project(s).")
        st.rerun()


def show_problems(results, name):
    lines = import_data.problems(results)
    if not lines:
        st.success("Every row is OK.")
        return
    ui.pages(
        f"import_{name}", lines, "notes on rows",
        ["Row", "Old project no", "Customer", "Type", "Reason"],
        lambda p: [ui.esc(p["row"]), ui.esc(p["old_no"]), ui.esc(p["customer"]),
                   ui.badge(p["kind"], tone=KINDS[p["kind"]]), ui.esc(p["reason"])])
    blocked = [r for r in results if r["errors"] or r["duplicate"]]
    errors = [r for r in blocked if not r["duplicate"]]
    if errors:
        st.download_button(
            f"⬇️ Download the {len(errors)} error row(s) as Excel",
            data=import_data.template(errors), file_name="rows-to-fix.xlsx", mime=XLSX,
            on_click="ignore", key=f"errors_{name}")


def show_last_result():
    last = st.session_state.get("import_result")
    if not last:
        return
    counts = import_data.counts(last["results"])
    with st.container(border=True, key="panel_import_result"):
        st.markdown(
            f"**Last import, {last['code']}:** {counts['ok']} imported, "
            f"{counts['errors']} with errors, {counts['duplicates']} already there.")
        skipped = [r for r in last["results"] if r["errors"] or r["duplicate"]]
        if skipped:
            st.markdown("These rows were **not** imported:")
            show_problems(skipped, "result")
        st.button("Close this summary", key="close_result",
                  on_click=lambda: st.session_state.pop("import_result", None))


def show_history():
    st.subheader("Import history")
    batches = import_data.history()
    if not batches:
        st.caption("Nothing has been imported yet.")
        return
    ui.pages(
        "batches", batches, "imports",
        ["Batch", "Date", "File", "Rows", "Imported", "Errors", "Already there", "Warnings",
         "Past visits", "State"],
        lambda b: [
            ui.esc(b["code"]), ui.esc(ui.day(b["imported_at"])), ui.esc(b["file_name"]),
            ui.esc(b["rows_total"]), ui.esc(b["rows_imported"]), ui.esc(b["rows_error"]),
            ui.esc(b["rows_duplicate"]), ui.esc(b["rows_warning"]),
            ui.esc(import_data.VISIT_CHOICES.get(b["visit_choice"], "")),
            ui.badge("Undone", label=f"Undone {ui.day(b['undone_at'])}", tone="grey")
            if b["undone_at"] else ui.badge("Imported", tone="green"),
        ])
    live = {b["id"]: b for b in batches if not b["undone_at"]}
    if not live:
        return
    chosen = st.selectbox(
        "Which import?", list(live), key="undo_which",
        format_func=lambda i: f"{live[i]['code']} - {live[i]['file_name']} "
                              f"({live[i]['rows_imported']} project(s))")
    if st.button("↩️ Undo this import", key="undo_ask"):
        st.session_state["undoing"] = chosen
    if st.session_state.get("undoing") != chosen:
        return
    codes = import_data.batch_projects(chosen)
    shown = ", ".join(codes[:15]) + (f" and {len(codes) - 15} more" if len(codes) > 15 else "")
    st.warning(
        f"Undo **{live[chosen]['code']}**? This removes {len(codes)} project(s) ({shown}) with "
        "their payments, notes, AMCs and visits. A backup copy of the database is made first.")
    with st.container(horizontal=True):
        yes = st.button("Yes, undo it", type="primary", key="undo_yes")
        st.button("Cancel", key="undo_no", on_click=lambda: st.session_state.pop("undoing", None))
    if yes:
        try:
            removed = import_data.undo(chosen)
        except ValueError as problem:
            st.error(str(problem))
            return
        st.session_state.pop("undoing", None)
        st.session_state.pop("import_result", None)
        st.session_state["message"] = f"{live[chosen]['code']} undone: {removed} project(s) removed."
        st.rerun()


# ---------------------------------------------------------------- one old project

def show_add_form():
    """The 'Add old project' box on the Projects page."""
    n = f"old{st.session_state.get('old_form', 0)}"
    with st.expander("➕ Add old project (one at a time)"):
        st.caption("For work that started before SolarFlow. No enquiry or quotation is made.")
        values = {}
        left, right = st.columns(2)
        values["old_no"] = left.text_input("Old project no *", key=f"{n}_old_no")
        values["customer"] = right.text_input("Customer name *", key=f"{n}_customer")
        values["phone"] = left.text_input("Phone", key=f"{n}_phone")
        values["site"] = right.text_input("Site", key=f"{n}_site")
        values["kw"] = left.text_input("kW *", key=f"{n}_kw")
        values["system_type"] = right.selectbox(
            "System type *", lists.active("system_type"), index=None, placeholder="Choose",
            key=f"{n}_system")
        values["stage"] = left.selectbox(
            "Stage *", STAGES, index=None, placeholder="Choose", key=f"{n}_stage")
        dates = {"min_value": date(1990, 1, 1), "max_value": date.today(), "value": None,
                 "format": "DD/MM/YYYY"}
        values["order_date"] = right.date_input("Order date *", key=f"{n}_ordered", **dates)
        choice = "completed"
        if values["stage"] == import_data.HANDOVER:
            values["handover_date"] = left.date_input(
                "Handover date *", key=f"{n}_handover", **dates)
            choice = st.radio(
                "Past AMC visits", list(import_data.VISIT_CHOICES),
                format_func=import_data.VISIT_CHOICES.get, key=f"{n}_visits")
        left, right = st.columns(2)
        values["order_value"] = left.text_input("Order value (₹) *", key=f"{n}_value")
        values["received"] = right.text_input("Amount received (₹)", key=f"{n}_received")
        values["handled_by"] = staff_box("Handled by", f"{n}_handled", where=left)
        values["care_of"] = contact_box("Care of", f"{n}_care")
        values["notes"] = st.text_area("Notes", key=f"{n}_notes")

        warned = st.session_state.get("old_warned")
        saved = st.button("Save old project", type="primary", key=f"{n}_save")
        anyway = bool(warned) and st.button("Save anyway", key=f"{n}_anyway")
        if saved or anyway:
            result = import_data.check([{"row": 1, "values": values}])[0]
            blocked = result["errors"] + ([result["duplicate"]] if result["duplicate"] else [])
            if blocked:
                st.session_state.pop("old_warned", None)
                st.error("Not saved:\n\n" + "\n".join(f"- {reason}" for reason in blocked))
                return
            if result["warnings"] and not (anyway and warned == result["warnings"]):
                st.session_state["old_warned"] = result["warnings"]
                st.rerun()
            try:
                batch, _ = import_data.add_one(values, choice)
            except ValueError as problem:
                st.error(str(problem))
                return
            code = import_data.project_of(values["old_no"])
            st.session_state.pop("old_warned", None)
            st.session_state["old_form"] = st.session_state.get("old_form", 0) + 1
            st.session_state["message"] = f"Added {code} (batch {batch})."
            st.rerun()
        if warned:
            st.warning("**Nothing is saved yet.** " + ". ".join(warned)
                       + ". Press **Save anyway**, or correct it and save again.")
