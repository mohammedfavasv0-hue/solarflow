# SolarFlow

A web app that follows a solar company's customer from the first phone call to years of after-sales service.

## The problem

A solar installer's work does not end at the sale. One customer passes through an enquiry, a quotation, an installation with staged payments, and years of maintenance visits. When these live in separate spreadsheets and documents, follow-ups get missed, payments run late and service visits are forgotten.

SolarFlow keeps them in one place, with every record linked by ID (ENQ-001, QUO-001, PRJ-001, AMC-001).

## Modules

**Enquiry → Quotation → Project → AMC → Service**

| Module | What it does |
|---|---|
| **Enquiry** | Records the customer, site, system size and source. Tracks status, follow-ups and why a lead was lost. |
| **Quotation** | Builds the bill of quantity and price, keeps versions, and produces a Word or PDF proposal. |
| **Project** | Created from a confirmed quotation. Tracks stages, payment milestones, costs and balance due. |
| **AMC** | Annual maintenance contract, opened at handover, with a visit schedule and due dates. |
| **Service** | Tickets for projects and AMCs, with priority, technician, parts and charges. |

A **Settings** page holds company details, staff and editable lists, and imports old projects from Excel (check first, then import, with history and undo).

## Screenshots

All screenshots show made-up demo data.

### Enquiry
![Enquiry list with status and conversion rate](screenshots/enquiry.png)

### Quotation
![Quotation list with quoted and confirmed value](screenshots/quotation.png)

### Projects
![Project board by stage with balance due](screenshots/projects.png)

### AMC
![Maintenance contracts with next visit due](screenshots/amc.png)

### Service
![Service tickets with priority and status](screenshots/service.png)

## How to run

Needs Python 3. PDF export also needs Microsoft Word on Windows; the rest of the app works without it.

```powershell
git clone https://github.com/mohammedfavasv0-hue/solarflow.git
cd solarflow
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python seed.py          # creates a database with made-up data
streamlit run app.py
```

## Tech

Python, Streamlit, SQLite.

## Status

All five modules and Settings are built. This is a portfolio project that runs locally for demonstration: it has no user login and is not deployed. All names, phone numbers, prices and company details in it are made up ("Demo Solar LLC").
