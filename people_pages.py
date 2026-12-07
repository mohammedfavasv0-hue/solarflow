"""The Staff, Contacts and Fix old names pages."""

import streamlit as st

import people
import ui


def _attempt(action, success):
    try:
        result = action()
    except ValueError as problem:
        st.error(str(problem))
        return
    st.session_state["people_form"] = st.session_state.get("people_form", 0) + 1
    st.session_state["message"] = success(result) if callable(success) else success
    st.rerun()


def show_staff():
    _show_list("staff", "staff member", "Role")


def show_contacts():
    st.caption("People who appear in 'Care of'.")
    _show_list("contact", "contact", "Type")


def _boxes(kind, key, group_label, person):
    groups = people.LISTS[kind][2]
    left, right = st.columns(2)
    name = left.text_input("Name *", value=person.get("name", ""), key=f"name_{key}")
    group = right.selectbox(
        f"{group_label} *", groups, key=f"group_{key}",
        index=groups.index(person["grp"]) if person else None, placeholder="Choose")
    phone = left.text_input("Phone", value=person.get("phone") or "", key=f"phone_{key}")
    status = right.selectbox(
        "Status", people.PERSON_STATUSES, key=f"status_{key}",
        index=people.PERSON_STATUSES.index(person.get("status", "Active")))
    return name, group, phone, status


def _show_list(kind, word, group_label):
    everyone = people.everyone(kind)
    number = st.session_state.get("people_form", 0)
    list_tab, add_tab, edit_tab = st.tabs(["📋 List", f"➕ Add {word}", f"✏️ Edit {word}"])
    with list_tab:
        if not everyone:
            st.info(f"No {word}s yet.")
        else:
            ui.table(
                ["Name", group_label, "Phone", "Status"],
                [[ui.esc(p["name"]), ui.esc(p["grp"]), ui.esc(p["phone"]), ui.badge(p["status"])]
                 for p in everyone])
    with add_tab:
        values = _boxes(kind, f"add_{kind}_{number}", group_label, {})
        if st.button(f"Add {word}", type="primary", key=f"add_{kind}"):
            _attempt(lambda: people.add(kind, *values), lambda name: f"Added {name}.")
    with edit_tab:
        if not everyone:
            st.caption("Nothing to edit yet.")
            return
        by_id = {p["id"]: p for p in everyone}
        chosen = st.selectbox(
            "Which one?", list(by_id), key=f"which_{kind}",
            format_func=lambda i: by_id[i]["name"])
        person = by_id[chosen]
        key = f"edit_{kind}_{chosen}_{hash(tuple(person.values()))}"
        st.caption(
            "To deactivate, set Status to Inactive. Changing the name changes it on all old "
            "records too, so for a different person add a new one instead.")
        values = _boxes(kind, key, group_label, person)
        if st.button("Save changes", type="primary", key=f"save_{kind}"):
            _attempt(
                lambda: people.update(kind, chosen, *values),
                lambda n: "Saved." + (f" The new name was written on {n} record(s)." if n else ""))
        if kind == "staff":
            _show_delete(person)


def _show_delete(person):
    with st.expander("🗑️ Delete this staff member"):
        if people.is_used(person):
            st.info(
                f"{person['name']} is used in records, so cannot be deleted. "
                "Set Status to Inactive instead.")
            return
        sure = st.checkbox("Yes, delete (not used in any record)", key=f"del_sure_{person['id']}")
        if st.button("Delete", key=f"delete_{person['id']}", disabled=not sure):
            _attempt(lambda: people.delete_staff(person["id"]), f"Deleted {person['name']}.")


# ------------------------------------------------------------------ fix old names

def show_fix_names():
    st.subheader("Fix old names")
    st.caption(
        "Names typed before there were dropdowns. Nothing changes until you tick the box and "
        "press the button for that name. The old spelling is kept in a change log.")
    staff_tab, contact_tab = st.tabs(["👷 Staff names", "🤝 Care of names"])
    with staff_tab:
        _fix("staff", "staff member", "Role")
    with contact_tab:
        _fix("contact", "contact", "Type")


def _places(item):
    return "\n".join(f"- {label}: {count}" for label, count in item["places"].items())


def _fix(kind, word, group_label):
    everyone = people.everyone(kind)
    waiting = people.unmatched(kind)
    if not waiting:
        st.success("Every name is matched.")
    else:
        st.markdown(f"**{len(waiting)} name(s) not matched**")
    by_id = {p["id"]: p for p in everyone}
    new = f"➕ Create a new {word}"
    for item in waiting:
        key = f"{kind}_{item['key']}"
        with st.container(border=True):
            st.text(" / ".join(item["spellings"]))
            st.markdown(_places(item))
            choice = st.selectbox(
                "Who is this?", list(by_id) + ["new"], index=None, key=f"map_{key}",
                placeholder="Choose, or create a new one",
                format_func=lambda i: new if i == "new" else
                f"{by_id[i]['name']} ({by_id[i]['grp']}, {by_id[i]['status']})")
            if choice is None:
                continue
            if choice == "new":
                person = {"name": people.tidy(item["name"]), "phone": "", "status": "Active",
                          "grp": "Technician" if item["technician"] else people.LISTS[kind][2][0]}
                values = _boxes(kind, f"new_{key}", group_label, person)
                target = values[0]
            else:
                target = by_id[choice]["name"]
                if item["technician"] and by_id[choice]["grp"] != "Technician":
                    st.warning("This name was used as a technician, but this person is not one.")
            sure = st.checkbox(
                f"Yes, change {item['count']} place(s) to '{people.tidy(target)}'",
                key=f"sure_{key}_{choice}")
            if st.button("Confirm this mapping", type="primary", key=f"confirm_{key}"):
                if not sure:
                    st.error("Please tick the box first.")
                    continue
                if choice == "new":
                    action = lambda: people.create_and_map(kind, item["key"], *values)
                else:
                    action = lambda: people.map_name(kind, item["key"], choice)
                _attempt(action, lambda n: f"Done. {n} place(s) changed.")

    different = people.other_spellings(kind)
    if different:
        st.markdown("**Matched, but written differently** (optional to tidy)")
    for item, person in different:
        key = f"{kind}_{item['key']}"
        with st.container(border=True):
            st.text(f"{' / '.join(item['spellings'])}  →  {person['name']}")
            sure = st.checkbox(f"Yes, use the spelling '{person['name']}'", key=f"tidy_sure_{key}")
            if st.button("Confirm", key=f"tidy_{key}", disabled=not sure):
                _attempt(lambda: people.map_name(kind, item["key"], person["id"]),
                         lambda n: f"Done. {n} place(s) changed.")
