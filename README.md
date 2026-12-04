# BizNest

**A Python desktop application for billing, inventory, and business management.**

[![Status](https://img.shields.io/badge/status-in%20development-orange)]()
[![Python](https://img.shields.io/badge/Python-3.10%2B-blue)]()
[![UI](https://img.shields.io/badge/UI-PySide6-41A8A8)]()

BizNest is an actively developed, configurable desktop application intended to bring day-to-day business workflows—products, stock, customers, suppliers, purchases, sales, expenses, and accounting reports—into one Windows-friendly workspace.

> **Development build notice:** This repository contains an incomplete development/QA version (2.7.3.2), not a production-ready commercial release. Features and workflows are still being implemented and tested. Do not use it as the sole system of record for a live business.

## Current project snapshot

- **Version in source:** `2.7.3.2`
- **Application type:** Desktop GUI
- **Primary platform:** Windows
- **Status:** Work in progress / QA
- **Data layer:** SQLite with SQLAlchemy ORM
- **UI framework:** PySide6

## Implemented areas

The current source includes working foundations and workflows for:

- Multi-business data separation and business switching
- Product, SKU, inventory, and stock workflows
- Customer and supplier records
- Purchase and sales invoice workflows
- GST-aware billing calculations
- Expense entry and partial/full settlement workflows
- Accounting vouchers and financial reports
- CSV, XLSX, and PDF export paths
- Configurable business profile and general preferences
- Automated tests for selected calculation, invoice, POS-line, and accounting workflows

The exact completeness and reliability of each workflow may vary. See `CHANGELOG.md` for version-level development notes.

## Known limitations and QA status

- POS and barcode workflows are still undergoing refinement.
- Windows GUI verification is still required for PDF layout, Excel logo placement, printing, and other visual behavior.
- The 2.7.3.2 QA notes report 26 automated tests passing at the time of that patch, but the test suite and source have since been packaged together here; run the commands below to verify locally.
- Some Settings sections are roadmap/configuration areas rather than fully integrated features.
- This project has not been declared production-ready.

## Technology stack

- Python
- PySide6
- SQLite
- SQLAlchemy
- openpyxl
- Pillow
- pytest (development/testing)

## Getting started (Windows)

1. Install Python 3.10 or newer.
2. Clone this repository.
3. Open Command Prompt in the project directory.
4. Create and activate a virtual environment:

   ```bat
   python -m venv .venv
   .venv\Scripts\activate
   ```

5. Install dependencies:

   ```bat
   python -m pip install -r requirements.txt
   ```

6. Start the application:

   ```bat
   python main.py
   ```

## Isolated QA database (recommended)

BizNest stores its database in the user's application data directory by default. For development and testing, use a separate data directory so that tests cannot accidentally touch a real business database.

In the same Command Prompt, before launching the app:

```bat
set BIZNEST_DATA_DIR=%LOCALAPPDATA%\BizNest_QA
python main.py
```

This creates/uses a separate QA database under `%LOCALAPPDATA%\BizNest_QA`. Do not point test builds at a live business data directory.

## Run automated tests

Install pytest if it is not already installed:

```bat
python -m pip install pytest
```

Then run:

```bat
python -m pytest -q -c /dev/null
```

On Windows, if `/dev/null` is not available, use:

```bat
python -m pytest -q
```

The tests cover selected business logic and source-level regression checks. They do not replace manual Windows GUI, database migration, PDF, or physical-printer testing.

## Data and security

- Never commit a real `biznest.db`, customer/supplier records, invoices, GST data, backups, or exported business reports.
- Do not commit `.env` files, credentials, API keys, certificates, or local configuration.
- Use synthetic test data only when sharing screenshots or reproductions.
- Back up databases before testing migrations or new builds.
- Report security issues privately; see `SECURITY.md`.

## Roadmap

- Continue POS and barcode workflow validation
- Complete invoice cancellation and accounting/stock reversal verification
- Improve print and export reliability
- Expand automated tests and migration coverage
- Complete remaining Settings integrations
- Prepare packaging, licensing, and release processes

## Contributing

This is currently a personal work-in-progress project. Bug reports and constructive feedback are welcome through GitHub Issues. Please do not upload private business data in issues.

## License

No open-source license has been applied yet. Until a license is added, all rights remain with the copyright holder; public visibility does not automatically grant permission to reuse, modify, or redistribute the code.
