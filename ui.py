"""The look of SolarFlow: left panel, page titles, cards, banners, badges and tables.

Only how things look. No saving, and no rules about the data.
"""

import html
import re
from datetime import date

import pandas as pd
import streamlit as st

import theme
from proposal import money

PAGE_SIZE = 10
DUE_SOON_DAYS = 7  # a visit due within this many days gets the "Due soon" badge

# page -> its line icon in the left panel
MENU = {
    "Enquiry": ":material/call:",
    "Quotation": ":material/description:",
    "Projects": ":material/view_kanban:",
    "AMC": ":material/event_repeat:",
    "Service": ":material/build:",
    "Settings": ":material/settings:",
}

BADGE_TONES = {
    "grey": ["new", "draft", "order confirmed", "skipped", "low priority", "medium priority",
             "inactive", "expired", "not due yet", "nothing to pay", "no quotation"],
    "blue": ["contacted", "sent", "upcoming", "procurement", "material procurement",
             "material delivered", "open", "scheduled"],
    "violet": ["site visit", "installation"],
    "amber": ["quoted", "due soon", "kseb approval", "commissioning", "in progress",
              "due now", "pending"],
    "green": ["confirmed", "completed", "closed", "handover", "paid", "received", "active"],
    "red": ["lost", "rejected", "overdue", "high priority", "payment overdue"],
}
TONE_OF = {word: tone for tone, words in BADGE_TONES.items() for word in words}

ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}( \d{2}:\d{2}(:\d{2})?)?$")
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


# ---------------------------------------------------------------- formats

def rupees(amount):
    """160000 becomes ₹1,60,000."""
    amount = amount or 0
    return f"-₹{money(-amount)}" if amount < 0 else f"₹{money(amount)}"


def day(value):
    """'2026-12-18' becomes '18 Dec 2026'. Anything that is not a date is left alone."""
    if not value:
        return ""
    text = value.isoformat() if isinstance(value, date) else str(value)
    if not ISO_DATE.match(text):
        return text
    try:
        d = date.fromisoformat(text[:10])
    except ValueError:
        return text
    time = f", {text[11:16]}" if len(text) > 10 else ""
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}{time}"


def shown(column, value):
    """How one value of a column looks on screen."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    if "(₹)" in column and not isinstance(value, str):
        return rupees(value)
    if isinstance(value, float):
        return f"{value:g}"
    return day(value) if isinstance(value, str) else str(value)


def esc(value):
    """Make typed text safe to put inside the page."""
    return html.escape(str("" if value is None else value)).replace("\n", "<br>")


def red(text):
    return f'<span class="sf-bad">{esc(text)}</span>'


def green(text):
    return f'<span class="sf-good">{esc(text)}</span>'


def red_if(condition, text):
    return red(text) if condition else esc(text)


# ---------------------------------------------------------------- badges

def badge(word, label=None, tone=None):
    """The one status badge used everywhere: a pill with a dot and the word."""
    if not word:
        return ""
    tone = tone or TONE_OF.get(str(word).lower(), "grey")
    if label is None:
        label = "Overdue" if word == "OVERDUE" else word
    return f'<span class="sf-badge sf-{tone}">{esc(label)}</span>'


def priority_badge(priority):
    return badge(f"{priority} priority") if priority else ""


def show_badges(*pills):
    pills = [p for p in pills if p]
    if pills:
        st.html(f'<div class="sf-row">{"".join(pills)}</div>')


# ---------------------------------------------------------------- page frame

def sun(size=28):
    rays = "".join(
        f'<line x1="12" y1="1.5" x2="12" y2="4.5" transform="rotate({a} 12 12)"/>'
        for a in range(0, 360, 45))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
            f'viewBox="0 0 24 24" fill="none" stroke="{theme.palette().SUN}" stroke-width="2" '
            f'stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="4.5"/>'
            f"{rays}</svg>")


def left_panel():
    """The name, the menu and the note. Returns the chosen page."""
    with st.sidebar:
        # st.markdown keeps the inline SVG; st.html would remove it. The text is fixed.
        st.markdown(f'<div class="sf-brand">{sun()}<span>SolarFlow</span></div>',
                    unsafe_allow_html=True)
        choice = st.radio(
            "Menu", list(MENU), key="menu", label_visibility="collapsed",
            format_func=lambda page: f"{MENU[page]} {page}")
        theme.switch_box()
        st.html('<div class="sf-note">Practice data only</div>')
    return choice


def header(title, line, action=None, key=None, args=()):
    """Page title with one short line, and the main button on the right."""
    left, right = st.columns([3, 1], vertical_alignment="center")
    with left:
        st.title(title)
        st.html(f'<div class="sf-line">{esc(line)}</div>')
    if action:
        label, callback = action
        right.button(label, type="primary", width="stretch", key=f"action_{key}",
                     on_click=callback, args=args)


def cards(items):
    """Summary cards. Each item is (label, number, note) or (label, number, note, 'red')."""
    boxes = []
    for item in items:
        label, value, note = item[:3]
        tone = item[3] if len(item) > 3 else None
        css = f" sf-{tone}-number" if tone else ""
        boxes.append(
            f'<div class="sf-card"><div class="sf-label">{esc(label)}</div>'
            f'<div class="sf-number{css}">{esc(value)}</div>'
            f'<div class="sf-small">{esc(note) or "&nbsp;"}</div></div>')
    st.html(f'<div class="sf-cards">{"".join(boxes)}</div>')


def chip(label, value, tone=None):
    """A small box: grey label above, bold value below. 'value' must already be safe."""
    css = f" sf-chip-{tone}" if tone else ""
    return (f'<div class="sf-chip{css}"><span class="sf-chip-label">{esc(label)}</span>'
            f'<span class="sf-chip-value">{value}</span></div>')


def detail_header(code, badges, name, line, chips):
    """The white header card of a detail page. 'badges' and 'chips' are safe html."""
    st.html(
        '<div class="sf-head">'
        f'<div class="sf-head-top"><div class="sf-code">{esc(code)}</div>'
        f'<div class="sf-row">{"".join(b for b in badges if b)}</div></div>'
        f'<div class="sf-head-name">{esc(name)}</div>'
        f'<div class="sf-head-line">{esc(line)}</div>'
        f'<div class="sf-chips">{"".join(chips)}</div></div>')


def rows_that_open(columns, rows, widths, numbers=()):
    """A list that fits the screen. Each row is (cells, more, late): click a row to see
    'more', a list of (label, safe html). All cells are safe html."""
    template = " ".join(f"{w}fr" for w in widths)
    style = f'style="grid-template-columns:{template}"'
    head = "".join(
        f'<div class="{"sf-num" if c in numbers else ""}">{esc(c)}</div>' for c in columns)
    body = []
    for cells, more, late in rows:
        tds = "".join(
            f'<div class="{"sf-num" if c in numbers else ""}">{cell}</div>'
            for c, cell in zip(columns, cells))
        extra = "".join(
            f'<div class="sf-more-item"><span class="sf-chip-label">{esc(label)}</span>'
            f'<span>{value or "–"}</span></div>' for label, value in more)
        body.append(
            f'<details class="sf-xrow{" sf-late-row" if late else ""}">'
            f'<summary class="sf-xgrid" {style}>{tds}</summary>'
            f'<div class="sf-more">{extra}</div></details>')
    st.html(f'<div class="sf-xtable"><div class="sf-xgrid sf-xhead" {style}>{head}</div>'
            f'{"".join(body) or "<div class=sf-xempty>Nothing here yet.</div>"}</div>')


def banner(key, text, label, callback, args=()):
    """The amber 'needs attention' strip, with a link."""
    with st.container(key=f"banner_{key}", horizontal=True, vertical_alignment="center",
                      horizontal_alignment="distribute"):
        st.html(f"<div>{esc(text)}</div>", width="content")
        st.button(f"{label} →", type="tertiary", key=f"banner_link_{key}",
                  on_click=callback, args=args)


def go_to(state_key, value):
    """Used by buttons: switch a page or a tab before the screen is redrawn."""
    st.session_state[state_key] = value


# ---------------------------------------------------------------- tables

def _cell_class(number, cell):
    if number:
        return "sf-num"
    # long text may wrap; dates and numbers stay on one line
    return "sf-wrap" if len(re.sub("<[^>]*>", "", cell)) > 24 else ""


def table(columns, rows, late=(), numbers=()):
    """A simple table. Cells must already be safe (use esc, badge, red ...)."""
    head = "".join(
        f'<th scope="col" class="{"sf-num" if c in numbers else ""}">{esc(c)}</th>'
        for c in columns)
    body = []
    for index, cells in enumerate(rows):
        tds = "".join(
            f'<td class="{_cell_class(c in numbers, cell)}">{cell}</td>'
            for c, cell in zip(columns, cells))
        css = "sf-late" if index < len(late) and late[index] else ""
        body.append(f'<tr class="{css}">{tds}</tr>')
    if not body:
        body.append(f'<tr><td colspan="{len(columns)}">Nothing here yet.</td></tr>')
    st.html(f'<div class="sf-table"><table><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>')


def plain_table(records):
    """A simple table straight from a list of dictionaries."""
    if not records:
        table(["Nothing yet"], [])
        return
    columns = list(records[0])
    table(columns, [[esc(shown(c, r[c])) for c in columns] for r in records],
          numbers=[c for c in columns if "(₹)" in c])


def pages(name, items, noun, columns, cells, late=None, numbers=()):
    """A table cut into pages, with 'Showing x of y', Previous and Next."""
    number_key, seen_key = f"page_{name}", f"page_seen_{name}"
    seen = tuple(item["id"] for item in items)
    if st.session_state.get(seen_key) != seen:  # the filters changed: back to page 1
        st.session_state[seen_key] = seen
        st.session_state[number_key] = 0
    last = max(0, (len(items) - 1) // PAGE_SIZE)
    number = min(st.session_state.get(number_key, 0), last)
    part = items[number * PAGE_SIZE:(number + 1) * PAGE_SIZE]
    table(columns, [cells(i) for i in part],
          late=[bool(late and late(i)) for i in part], numbers=numbers)
    with st.container(horizontal=True, vertical_alignment="center",
                      horizontal_alignment="distribute"):
        first = number * PAGE_SIZE + 1 if part else 0
        st.html(f'<div class="sf-small">Showing {first}–{number * PAGE_SIZE + len(part)} '
                f"of {len(items)} {esc(noun)}</div>", width="content")
        with st.container(horizontal=True, width="content"):
            st.button("‹ Previous", key=f"previous_{name}", disabled=number == 0,
                      on_click=go_to, args=(number_key, number - 1))
            st.button("Next ›", key=f"next_page_{name}", disabled=number >= last,
                      on_click=go_to, args=(number_key, number + 1))


def grid(records, label=None):
    """Streamlit's own table: every column, sortable and searchable."""
    if not records:
        return
    frame = pd.DataFrame(records)
    view = frame.style.format({c: (lambda v, c=c: shown(c, v)) for c in frame.columns})
    if label is None:
        st.dataframe(view, hide_index=True)
        return
    with st.expander(label):
        st.dataframe(view, hide_index=True)


def download_row():
    """A place on the right for the Excel button."""
    return st.container(horizontal=True, horizontal_alignment="right")


# ---------------------------------------------------------------- styles

def style():
    c = theme.palette()
    tones = "".join(
        f".sf-{name}{{background:{back};color:{text}}}"
        for name, (back, text) in c.TONES.items())
    chip_tones = "".join(
        f".sf-chip-{name}{{background:{c.TONES[name][0]};border-color:{c.TONES[name][0]}}}"
        f".sf-chip-{name} .sf-chip-value{{color:{c.TONES[name][1]}}}"
        for name in ("green", "amber", "red"))
    st.html("""<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
</style>""")
    st.html(f"""<style>
/* one font everywhere (icons keep their own) */
html, body, .stApp, .stApp *:not([data-testid="stIconMaterial"]):not([class*="material"]):not([role="img"]):not(code):not(pre){{
  font-family:'Inter',system-ui,'Segoe UI',Arial,sans-serif !important}}
.stApp{{font-size:14px;color:{c.TEXT}}}
[data-testid="stCaptionContainer"], [data-testid="stWidgetLabel"] p{{font-size:12px;color:{c.TEXT_SECOND}}}

/* left panel */
.sf-brand{{display:flex;align-items:center;gap:10px;font-size:22px;font-weight:700;
  color:{c.ON_PRIMARY};padding:0 4px 8px}}
.sf-note{{font-size:14px;color:{c.PANEL_MUTED};padding:12px 4px 0;
  border-top:1px solid {c.PANEL_HOVER}}}
.st-key-menu, .st-key-menu .stRadio, .st-key-menu [role="radiogroup"]{{width:100%}}
.st-key-menu [role="radiogroup"]{{gap:4px;min-height:calc(100vh - 330px)}}
.st-key-menu [role="radiogroup"] label{{width:100%;min-height:44px;margin:0;padding:8px 12px;
  border-radius:8px;align-items:center;cursor:pointer}}
.st-key-menu [role="radiogroup"] label:hover{{background:{c.PANEL_HOVER}}}
.st-key-menu [role="radiogroup"] > div{{width:100%}}
.st-key-menu label > div{{width:100%;align-items:center}}
.st-key-menu label p{{font-size:16px;line-height:28px;margin:0}}
.st-key-menu label span[role="img"]{{font-size:20px;vertical-align:middle;margin-right:8px}}
.st-key-menu label > div > div:not([data-testid="stMarkdownContainer"]){{display:none}}
.st-key-menu [role="radiogroup"] label:has(input:checked){{background:{c.PRIMARY}}}
.st-key-menu [role="radiogroup"] label:has(input:checked) *{{color:{c.ON_PRIMARY}}}
.st-key-menu [role="radiogroup"] label:has(input:focus-visible){{outline:2px solid {c.SUN}}}
.st-key-menu [role="radiogroup"] > :last-child{{margin-top:auto}}

/* the Light / Night switch */
.st-key-theme_switch, .st-key-theme_switch [role="radiogroup"]{{width:100%}}
.st-key-theme_switch [role="radiogroup"] button{{flex:1 1 0;min-width:0;min-height:40px;
  padding:0 4px;background:{c.PANEL} !important;border-color:{c.PANEL_MUTED} !important;
  color:{c.PANEL_TEXT} !important}}
.st-key-theme_switch [role="radiogroup"] button:hover{{background:{c.PANEL_HOVER} !important}}
.st-key-theme_switch [role="radiogroup"] button[aria-checked="true"]{{
  background:{c.PRIMARY} !important;border-color:{c.PRIMARY} !important}}
.st-key-theme_switch [role="radiogroup"] button[aria-checked="true"] *{{
  color:{c.ON_PRIMARY} !important}}

/* the chosen tab */
[data-testid="stTab"][aria-selected="true"] p{{color:{c.ACCENT}}}

/* buttons and boxes */
.stButton button, .stDownloadButton button, .stFormSubmitButton button{{min-height:40px;
  font-weight:500}}
[data-testid="stBaseButton-secondary"], [data-testid="stBaseButton-secondaryFormSubmit"]{{
  background:{c.CARD};border:1px solid {c.INPUT_BORDER};color:{c.TEXT}}}
[data-testid="stBaseButton-secondary"]:hover:enabled{{border-color:{c.PRIMARY};color:{c.ACCENT}}}
[data-testid^="stBaseButton-primary"]{{color:{c.ON_PRIMARY}}}
[data-testid^="stBaseButton-primary"]:hover:enabled{{background:{c.PRIMARY_HOVER};
  border-color:{c.PRIMARY_HOVER};color:{c.ON_PRIMARY}}}
[class*="st-key-action_"] button{{min-height:44px;font-weight:600}}
[data-testid="stTextInputRootElement"], [data-testid="stTextAreaRootElement"],
[data-testid="stNumberInputContainer"], [data-testid="stSelectbox"] [role="group"],
[data-testid="stDateInput"] div:has(> [data-testid="stDateInputField"]){{min-height:40px;
  border-color:{c.INPUT_BORDER};background:{c.INPUT_BACK}}}
[data-testid="stTextInputRootElement"]:focus-within,
[data-testid="stTextAreaRootElement"]:focus-within,
[data-testid="stNumberInputContainer"]:focus-within,
[data-testid="stSelectbox"] [role="group"]:focus-within,
[data-testid="stDateInput"] div:has(> [data-testid="stDateInputField"]):focus-within{{
  border-color:{c.PRIMARY}}}
[class*="st-key-filters_"] [data-testid="stTextInputRootElement"],
[class*="st-key-filters_"] [data-testid="stSelectbox"] [role="group"],
[class*="st-key-filters_"] [data-testid="stDateInput"] div:has(> [data-testid="stDateInputField"])
  {{min-height:44px;height:44px}}

[data-testid="stTextInputRootElement"], [data-testid="stTextAreaRootElement"],
[data-testid="stNumberInputContainer"], [data-testid="stSelectbox"] [role="group"]
  {{background:{c.INPUT_BACK}}}

/* use the width of the window */
[data-testid="stMainBlockContainer"]{{max-width:1200px;margin:0 auto;padding:1.5rem 2rem 3rem}}
[data-testid="stHeader"]{{background:transparent;height:2.25rem;min-height:0}}
[data-testid="stMainBlockContainer"] [data-testid="stVerticalBlock"]{{gap:16px}}
[data-testid="stHeading"]{{padding-top:8px}}
h1{{font-size:28px;font-weight:700;margin:0;padding:0}}
h2, h3{{font-size:18px;font-weight:600}}

[data-testid="stDateInput"] div:has(> [data-testid="stDateInputField"]),
[data-testid="stDateInputField"]{{border-color:{c.INPUT_BORDER}}}
[class*="st-key-filters_"] [data-testid="stDateInputField"]{{min-height:42px}}

/* white cards */
[class*="st-key-panel_"], [data-testid="stForm"], [data-testid="stExpander"] details{{
  background:{c.CARD};border:1px solid {c.BORDER};border-radius:12px}}

/* the project board scrolls sideways when the window is narrow */
.st-key-board [data-testid="stHorizontalBlock"]{{flex-wrap:nowrap;overflow-x:auto;gap:12px;
  padding-bottom:8px}}
.st-key-board [data-testid="stColumn"]{{flex:1 0 214px;min-width:214px}}
.st-key-board [data-testid="stColumn"] [data-testid="stElementContainer"]:first-child .sf-row
  {{flex-wrap:nowrap}}

/* title line, cards, banner */
.sf-line{{color:{c.TEXT_SECOND};font-size:14px;margin-top:-10px}}
.sf-cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:16px;
  align-items:stretch}}
.sf-card{{background:{c.CARD};border:1px solid {c.BORDER};border-radius:12px;padding:16px;
  display:flex;flex-direction:column;justify-content:flex-start;min-height:110px}}
.sf-label{{color:{c.TEXT_SECOND};font-size:13px}}
.sf-number{{font-size:28px;
  font-weight:700;color:{c.TEXT};line-height:1.3}}
.sf-number.sf-red-number{{color:{c.RED_TEXT}}}
.sf-number.sf-green-number{{color:{c.GREEN_TEXT}}}
.sf-small{{color:{c.TEXT_SECOND};font-size:12px}}

/* header card of a detail page */
.sf-head{{background:{c.CARD};border:1px solid {c.BORDER};border-radius:12px;padding:20px 24px}}
.sf-head-top{{display:flex;justify-content:space-between;align-items:center;gap:12px;
  flex-wrap:wrap}}
.sf-code{{font-size:28px;font-weight:700;color:{c.TEXT};line-height:1.2}}
.sf-head-name{{font-size:20px;font-weight:600;color:{c.TEXT};margin-top:8px}}
.sf-head-line{{font-size:14px;color:{c.TEXT_SECOND};margin-top:2px}}
.sf-chips{{display:flex;flex-wrap:wrap;gap:10px;margin-top:16px}}
.sf-chip{{display:flex;flex-direction:column;gap:2px;min-width:0;padding:8px 12px;
  background:{c.TABLE_HEAD};border:1px solid {c.BORDER};border-radius:8px}}
.sf-chip-label{{font-size:12px;color:{c.TEXT_SECOND};font-weight:400}}
.sf-chip-value{{font-size:14px;font-weight:700;color:{c.TEXT}}}
{chip_tones}

/* a list that fits the screen; click a row to see more */
.sf-xtable{{background:{c.CARD};border:1px solid {c.BORDER};border-radius:12px;overflow:hidden}}
.sf-xgrid{{display:grid;gap:8px;align-items:center;padding:10px 14px;font-size:14px;
  list-style:none}}
.sf-xgrid > div{{min-width:0;overflow-wrap:anywhere}}
.sf-xhead{{background:{c.TABLE_HEAD};color:{c.TEXT_SECOND};font-weight:600;font-size:13px;
  border-bottom:1px solid {c.BORDER}}}
.sf-xrow{{border-bottom:1px solid {c.BORDER}}}
.sf-xrow:last-child{{border-bottom:0}}
.sf-xrow:nth-of-type(even){{background:{c.ZEBRA}}}
.sf-xrow.sf-late-row{{background:{c.LATE_ROW}}}
.sf-xrow summary{{cursor:pointer;min-height:44px}}
.sf-xrow summary::-webkit-details-marker{{display:none}}
.sf-xrow summary::marker{{content:""}}
.sf-xrow summary:hover{{background:{c.TABLE_HEAD}}}
.sf-xrow summary > div:last-child{{color:{c.ACCENT};font-weight:600}}
.sf-xrow summary > div:last-child::after{{content:" ▾"}}
.sf-xrow[open] summary > div:last-child::after{{content:" ▴"}}
.sf-more{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px 16px;
  padding:4px 14px 16px}}
.sf-more-item{{display:flex;flex-direction:column;gap:2px;font-size:14px;color:{c.TEXT};
  overflow-wrap:anywhere}}
.sf-xtable .sf-num{{text-align:right;padding-right:20px}}
.sf-xempty{{padding:16px;color:{c.TEXT_SECOND}}}
[class*="st-key-banner_"]{{background:{c.AMBER_BACK};color:{c.AMBER_TEXT};
  border-radius:12px;padding:4px 16px}}
[class*="st-key-banner_"] button{{color:{c.AMBER_TEXT};text-decoration:underline;font-weight:600}}

/* badges */
.sf-row{{display:flex;flex-wrap:wrap;gap:6px;align-items:center}}
.sf-badge{{display:inline-flex;align-items:center;gap:6px;border-radius:999px;
  padding:2px 10px;font-size:13px;font-weight:500;white-space:nowrap}}
.sf-badge::before{{content:"";width:7px;height:7px;border-radius:50%;background:currentColor}}
{tones}

/* tables */
.sf-table{{overflow-x:auto;background:{c.CARD};border:1px solid {c.BORDER};border-radius:12px}}
.sf-table table{{width:100%;border-collapse:collapse;font-size:14px;margin:0}}
.sf-table th{{background:{c.TABLE_HEAD};color:{c.TEXT_SECOND};font-weight:600;
  text-align:left;white-space:nowrap}}
.sf-table th, .sf-table td{{padding:12px 10px;border:0;border-bottom:1px solid {c.BORDER};
  vertical-align:middle;white-space:nowrap}}
.sf-table td.sf-wrap{{white-space:normal;min-width:150px}}
.sf-table tbody tr:last-child td{{border-bottom:0}}
.sf-table .sf-num{{text-align:right;white-space:nowrap}}
.sf-table tbody tr:nth-child(even):not(.sf-late) td{{background:{c.ZEBRA}}}
.sf-table tr.sf-late td{{background:{c.LATE_ROW}}}
.sf-bad{{color:{c.RED_TEXT};font-weight:600}}
.sf-good{{color:{c.GREEN_TEXT};font-weight:600}}
.sf-project{{font-size:14px;color:{c.TEXT};overflow-wrap:anywhere;line-height:1.6}}
.sf-project .sf-muted{{color:{c.TEXT_SECOND}}}
</style>""")
