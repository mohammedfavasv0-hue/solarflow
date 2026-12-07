"""Fills the Word template with a quotation, and turns it into a PDF."""

import base64
import io
import re
import subprocess
import sys
import tempfile
import zipfile
from datetime import date, datetime
from pathlib import Path

from docxtpl import DocxTemplate
from jinja2.sandbox import SandboxedEnvironment
from PIL import Image

import people
import quotation_data

FOLDER = Path(__file__).parent
TEMPLATE = FOLDER / "templates" / "proposal_template.docx"
UPLOADS = FOLDER / "templates" / "uploads"
# Placeholder pictures inside the template, replaced by uploads from the Settings page
PICTURES = {"payment_qr": "word/media/payment_qr.png", "logo": "word/media/company_logo.png"}
CONNECTION = {"On-grid": "Grid Connected", "Off-grid": "Off-Grid", "Hybrid": "Hybrid"}


class PdfNotAvailable(Exception):
    pass


def money(amount, always_paise=False):
    """Indian style: 225000 becomes 2,25,000."""
    whole, paise = f"{amount:.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    if head:
        head = re.sub(r"\B(?=(\d{2})+$)", ",", head)
        tail = f"{head},{tail}"
    return f"{tail}.{paise}" if always_paise or paise != "00" else tail


def _lines(text):
    return [line.strip() for line in (text or "").splitlines() if line.strip()]


def _make(row):
    """The brand and the model are printed together in the 'make' column."""
    brand, make = row.get("brand") or "", row.get("make") or ""
    return make if brand.lower() in make.lower() else f"{brand} {make}".strip()


def template_path(settings):
    """The uploaded template if there is one, otherwise the original."""
    name = settings.get("template_file")
    path = UPLOADS / Path(name).name if name else TEMPLATE
    return path if path.is_file() else TEMPLATE


def _render(source, values):
    template = DocxTemplate(source)
    # the sandbox stops an uploaded file from running anything on the computer
    template.render(values, jinja_env=SandboxedEnvironment(autoescape=True))
    filled = io.BytesIO()
    template.save(filled)
    return filled.getvalue()


def save_template(data):
    """Check an uploaded template, keep it, and return (file name, warning text)."""
    sample = {k: "Sample" for k in quotation_data.TEXT_FIELDS}
    sample.update(
        {k: 1 for k in quotation_data.NUMBER_FIELDS}, total=1, ref_no="X/001", validity_days=30,
        quote_date=date.today().isoformat(), system_type="On-grid", scope_items=[],
        boq=[{k: "Sample" for k in quotation_data.BOQ_KEYS}], pay_advance=40, pay_delivery=50,
        pay_commission=10,
    )
    values = build_values(sample, quotation_data.get_settings())
    try:
        unknown = DocxTemplate(io.BytesIO(data)).get_undeclared_template_variables() - set(values)
        if not unknown:
            _render(io.BytesIO(data), values)
        with zipfile.ZipFile(io.BytesIO(data)) as inside:
            files = set(inside.namelist())
    except Exception as problem:  # a broken file can fail in many different ways
        raise ValueError(f"This file cannot be used as a template: {problem}")
    if unknown:
        raise ValueError(f"The template has markers the app does not know: {', '.join(sorted(unknown))}")
    UPLOADS.mkdir(parents=True, exist_ok=True)
    name = f"proposal-{datetime.now():%Y%m%d-%H%M%S-%f}.docx"
    (UPLOADS / name).write_bytes(data)
    lost = [label for label, file in PICTURES.items() if file not in files]
    warning = (f"Note: the picture placeholder(s) for {', '.join(lost)} were not found, so the "
               "uploaded picture(s) will not be placed in this template." if lost else "")
    return name, warning


def build_values(q, settings):
    """One value for every {{ marker }} in the template."""
    total = q["total"]
    split = [q["pay_advance"], q["pay_delivery"], q["pay_commission"]]
    amounts = quotation_data.payment_amounts(total, *split)
    values = {k: (q[k] or "") for k in quotation_data.TEXT_FIELDS}
    values.update({k: settings[k] for k in [
        "company_name", "company_address", "company_phone", "company_phone2",
        "bank_account_type", "bank_account_name", "bank_name", "bank_account_no", "bank_ifsc",
        "signatory", "signatory_title", "signatory_phone", "prepared_title", "approved_title",
        "company_email",
    ]})
    values.update(
        ref_no=q["ref_no"],
        date=date.fromisoformat(q["quote_date"]).strftime("%d-%m-%Y"),
        validity=q["validity_days"],
        option=q["option_letter"],
        kw=f"{q['kw']:g}",
        system_type=(q["system_type"] or "").replace("grid", "Grid"),
        connection=CONNECTION.get(q["system_type"], q["system_type"] or ""),
        units_month=f"{q['units_month']:g}",
        area_sqft=f"{q['area_sqft']:g}",
        gen_day=f"{q['gen_day']:g}",
        tilt=q["tilt_angle"] or "",
        boq=[{**row, "make": _make(row)} for row in q["boq"]],
        scope_items=[
            {"name": s["name"], "amount": f"₹{money(s['amount'])} /-" if s["amount"] else "-"}
            for s in q["scope_items"]
        ],
        package_price=money(q["package_price"]),
        grand_total=money(total, always_paise=True),
        grand_total_short=money(total),
        terms=_lines(q["terms"]),
        warranty_lines=_lines(q["warranty_text"]),
    )
    # a contact person from the Staff list is printed with role and phone
    staff = next(
        (s for s in people.everyone("staff") if s["name"] == q["contact_person"]), None)
    if staff:
        phone = f" : {staff['phone']}" if staff["phone"] else ""
        values["contact_person"] = f"{staff['name']} ({staff['grp']}){phone}"
    for n, (percent, amount) in enumerate(zip(split, amounts), start=1):
        values[f"pay{n}"] = f"{percent:g}"
        values[f"pay{n}_amount"] = money(amount)
    return values


def fill_word(q, settings=None):
    """Return the filled proposal as .docx file contents."""
    settings = settings or quotation_data.get_settings()
    filled = _render(template_path(settings), build_values(q, settings))
    uploads = {
        name: base64.b64decode(settings[key]) for key, name in PICTURES.items() if settings[key]
    }
    return _swap_pictures(filled, uploads) if uploads else filled


def _swap_pictures(docx, uploads):
    """Put uploaded pictures where the placeholders are, without stretching them."""
    result = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(docx)) as source:
        with zipfile.ZipFile(result, "w", zipfile.ZIP_DEFLATED) as target:
            for item in source.infolist():
                data = source.read(item.filename)
                if item.filename in uploads:
                    data = _fit(uploads[item.filename], Image.open(io.BytesIO(data)).size)
                target.writestr(item, data)
    return result.getvalue()


def _fit(picture, size):
    """Centre the picture on a see-through sheet of the placeholder's size."""
    sheet = Image.new("RGBA", size, (255, 255, 255, 0))
    new = Image.open(io.BytesIO(picture)).convert("RGBA")
    scale = min(size[0] / new.width, size[1] / new.height)
    new = new.resize((max(1, int(new.width * scale)), max(1, int(new.height * scale))))
    sheet.paste(new, ((size[0] - new.width) // 2, (size[1] - new.height) // 2), new)
    png = io.BytesIO()
    sheet.save(png, "PNG")
    return png.getvalue()


def to_pdf(docx):
    """Ask Microsoft Word to save the document as PDF. Return the PDF contents."""
    with tempfile.TemporaryDirectory() as folder:
        source, target = Path(folder) / "proposal.docx", Path(folder) / "proposal.pdf"
        source.write_bytes(docx)
        try:
            # Word runs in a separate process, so a problem there cannot freeze the app
            result = subprocess.run(
                [sys.executable, str(FOLDER / "word_to_pdf.py"), str(source), str(target)],
                capture_output=True, text=True, errors="replace", timeout=180,
            )
        except subprocess.TimeoutExpired:
            raise PdfNotAvailable("Word took too long. Close any open Word pop-ups and retry.")
        if result.returncode != 0 or not target.exists():
            lines = (result.stderr or "").strip().splitlines()
            raise PdfNotAvailable(lines[-1] if lines else "Word could not create the PDF.")
        return target.read_bytes()


def file_name(q, extension):
    customer = re.sub(r"[^A-Za-z0-9]+", "_", q["customer"]).strip("_")[:40]
    return f"{q['code']}_{customer or 'proposal'}.{extension}"
