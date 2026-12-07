"""The name dropdowns used on every page."""

import streamlit as st

import people


def _labeller(everyone, technicians):
    def label(option):
        if option == "":
            return "Not chosen"
        if option in ("All", people.ADD_CONTACT):
            return option
        person = people.find(everyone, option)
        if person is None:
            return f"{option} (old name, not matched)"
        if person["name"] != option:
            return f"{option} (old spelling)"
        if person["status"] == "Inactive":
            return f"{option} (inactive)"
        if technicians and person["grp"] != "Technician":
            return f"{option} (not a technician)"
        return option

    return label


def _box(label, key, current, kind, technicians, extra=(), where=st):
    current = current or ""
    options = [""] + people.active_names(kind, technicians)
    # an old record keeps showing its own name, even if inactive or never matched
    for value in (current, st.session_state.get(key)):
        if value and value not in options and value not in extra:
            options.append(value)
    options += list(extra)
    settings = {}
    if key not in st.session_state:
        settings["index"] = options.index(current)
    return where.selectbox(
        label, options, key=key,
        format_func=_labeller(people.everyone(kind), technicians), **settings)


def staff_box(label, key, current="", technicians=False, where=st):
    """A dropdown of Active staff. Returns the name, or '' when nothing is chosen."""
    return _box(label, key, current, "staff", technicians, where=where)


def _save_new_contact(key):
    state = st.session_state
    try:
        name = people.add("contact", state.get(f"{key}_name"), state.get(f"{key}_type"),
                          state.get(f"{key}_phone"))
    except ValueError as problem:
        state[f"{key}_problem"] = str(problem)
    else:
        state[key] = name  # the new contact is now chosen in the dropdown


def contact_box(label, key, current=""):
    """The 'Care of' dropdown, with a way to add a new contact."""
    chosen = _box(label, key, current, "contact", False, extra=[people.ADD_CONTACT])
    if chosen == people.ADD_CONTACT:
        with st.container(border=True):
            st.text_input("New contact name *", key=f"{key}_name")
            st.selectbox("Type *", people.CONTACT_TYPES, key=f"{key}_type")
            st.text_input("Contact phone", key=f"{key}_phone")
            st.button("Save new contact", key=f"{key}_save",
                      on_click=_save_new_contact, args=(key,))
            problem = st.session_state.pop(f"{key}_problem", None)
            if problem:
                st.error(problem)
    return chosen


def filter_box(label, saved_values, key, kind="staff", technicians=False, where=st):
    """'All', the Active people, and any other name found on the records being filtered."""
    everyone = people.everyone(kind)
    options = ["All"] + people.active_names(kind, technicians)
    seen = {people.match_key(o) for o in options}
    for value in sorted((v for v in saved_values if v), key=str.lower):
        if people.match_key(value) not in seen:
            person = people.find(everyone, value)
            options.append(person["name"] if person else value)
            seen.add(people.match_key(value))
    return where.selectbox(label, options, key=key,
                           format_func=_labeller(everyone, technicians))
