"""Fills a new database with made-up data. Run once: python seed.py"""

from datetime import date

import database
import lists
import project_data
import quotation_data
import service_data
from database import STAGES

STAFF = "Asha Menon (Dummy)"

# customer, phone, site, kW, package price, how many stages to move forward
CUSTOMERS = [
    ("Demo Bakery", "9000000201", "Kochi", 10.0, 500000, len(STAGES) - 1),  # handed over: AMC
    ("Demo Residence", "9000000202", "Thrissur", 3.0, 180000, 3),           # being installed
    ("Demo Clinic", "9000000203", "Kozhikode", 5.0, 280000, None),          # quotation sent
]


def add_customer(name, phone, site, kw, price, stages):
    code = database.add_enquiry({
        "customer": name, "phone": phone, "site": site, "kw": kw,
        "source": lists.first("source"), "handled_by": STAFF,
    })
    enquiry = database.get_enquiries(code)[0]
    database.update_enquiry_status(enquiry["id"], "Site Visit", site_visit_date=date.today())
    quotation_id, _ = quotation_data.create_quotation(enquiry["id"])
    quotation = quotation_data.get_quotation(quotation_id)
    quotation.update(package_price=price, status="Sent", scope_items=[],
                     quote_date=date.today())
    quotation_data.update_quotation(quotation_id, quotation)
    if stages is None:
        return None
    project_code, _ = quotation_data.confirm_quotation(quotation_id)
    project = next(p for p in project_data.all_projects() if p["code"] == project_code)
    for milestone in project["milestones"]:
        # pay everything for a finished project, only the advance for a running one
        if milestone["name"] == "Advance" or stages == len(STAGES) - 1:
            project_data.record_payment(
                project["id"], milestone["name"], milestone["due"], date.today(), STAFF)
    for step in range(stages):
        project_data.move_forward(project["id"], STAGES[step], STAFF)
    return project["id"]


def main():
    database.init_db()
    if quotation_data.get_quotations():
        print("The database already has data. Nothing was added.")
        return
    project_ids = [add_customer(*row) for row in CUSTOMERS]
    service_data.create_ticket({
        "project_id": project_ids[0], "amc_id": service_data.get_amcs(project_ids[0])[0]["id"],
        "phone": CUSTOMERS[0][1], "site": CUSTOMERS[0][2], "issue_type": "Breakdown",
        "priority": "High", "description": "Inverter shows an error light (made-up).",
        "reported_by": STAFF, "reported_on": date.today(),
    })
    print("Demo data added.")


if __name__ == "__main__":
    main()
