# Changelog

## 2.7.2.4 — POS Enter / Dialog Completion Guard QA
- Consume Enter at the POS scan field so it cannot activate a parent/default dialog button.
- Guard both `accept()` and `done(Accepted)` for the parent sales invoice dialog.
- Version metadata updated to 2.7.2.4.

# BizNest 2.7.2 QA patch — POS dialog safety

- Hardened the nested Add/Edit Sales Item dialog so its Save/Cancel controls are not Qt default buttons.
- Wired item-dialog Save and Cancel directly to that dialog's own validation/close handlers.
- Hardened the parent New Sales Invoice Save/Cancel controls against unintended default-button activation.
- This is a targeted mitigation for the reported issue where saving an item unexpectedly closed and saved the parent invoice. Windows GUI reproduction is still required before treating the defect as resolved.

# Changelog

## BizNest 2.5.11 — Expense settlement
- Added double-click expense details with original voucher, category, amount, tax and payment information.
- Added full settlement for unpaid expenses through a separate EXPENSE_PAYMENT journal voucher.
- Settlement debits Accrued Expense Payables and credits the selected Cash/Bank account.
- Original expense voucher remains unchanged; expense status and payment method update only in the same successful database transaction as the settlement journal.
- Added duplicate-settlement protection using a tenant-scoped idempotency source key.
- Added an automated isolated-database settlement test.


## BizNest 2.5.10 — Expenses foundation
- Replaced the Expenses placeholder with an operational expense register and entry dialog.
- Added paid and unpaid expense workflows.
- Added GST calculation for intra-state (CGST + SGST) and inter-state (IGST) expenses.
- Automatically posts balanced EXPENSE journal vouchers to the selected expense account and the relevant cash/bank or accrued-expense-payables account.
- Added the tenant-scoped `business_expenses` table using SQLAlchemy's additive `create_all` schema behavior; existing business data is not reset.
- Added Accrued Expense Payables (2020) to the seeded chart of accounts for unpaid expenses.

## BizNest 2.5.9
- Balance Sheet exports and Journal Voucher details improvements.

## BizNest 2.5.12 — Expense management improvements
- Added partial expense settlement with separate balanced payment vouchers and payment history.
- Expense status now transitions UNPAID → PARTIAL → PAID based on cumulative payments.
- Added outstanding, paid and total amounts to the expense register and details.
- Added date-range and payment-status filters, CSV export and expense category summaries.
- Added an additive `expense_payments` table; existing records and original expense vouchers are retained.
- Added isolated-database tests for partial and full settlement.


## 2.6.0 — Settings foundation
- Replaced the single-card Settings page with a professional left-navigation settings workspace.
- Added Company & Business Profile entry point.
- Added per-business General Preferences storage for default unit, inventory valuation preference, inventory identifier, negative-stock preference, multi-unit preference, manufacturing preference, decimal quantity preference, sale-price-change preference, and round-off preference.
- Added clearly identified roadmap sections for Billing, Taxation, Sequences, Printing, Payments, Email, Users & Security, Backup & Restore, Reset Data, Staff Integration, and Licensing.
- Added a new `business_preferences` table. Existing business and accounting records are not modified.
- Important: preferences that are labelled as planned/not yet enforced are configuration placeholders; they do not claim to alter billing, stock, or manufacturing workflows until those integrations are implemented and tested.


## 2.6.1 – Billing Settings Foundation
- Added per-business Billing Settings for billing engine, default document type, item search, sale linking, barcode quick billing, item images, tax-inclusive price preference, credit warning, and price-history display.
- Enforced General Settings for decimal quantities and sale-price editing in the sales item dialog.
- Enforced the negative-stock preference in sales invoice validation.
- Settings that require new document types, POS/barcode integrations, product imagery, credit-limit data, or price-history queries are explicitly identified as saved preferences awaiting workflow integration.


## 2.6.2 — Billing workflow integration (initial)
- Tax-inclusive selling-price preference is now applied by the shared sales calculation service: GST is extracted from the entered gross price before discount and tax allocation.
- Sales item entry now labels the unit-price field as inclusive or exclusive of GST according to the active business preference.
- Default item search preference is consulted by the product lookup service while retaining SKU, barcode and name fallback matching for compatibility.
- Existing tax-exclusive calculation path is preserved when the preference is off.
- Added calculation tests for tax-exclusive, tax-inclusive and discounted tax-inclusive invoices.
- Not yet implemented in this release: POS-specific layout, physical barcode workflow, credit-limit thresholds (customer model has no credit-limit field), round-off accounting presentation, non-GST document types, item-image rendering, last purchase/recent sale price display, and sale-account linking changes. These require additional data/workflow design and are not represented as complete.

## 2.7.2.1 POS nested-dialog safety QA (experimental)

- Replaced the Add/Edit Sales Item dialog's nested QDialogButtonBox with explicit standalone Save item and Cancel buttons.
- Disabled the parent invoice Save and Cancel buttons while Add, Quick Scan, or Edit item child dialogs are executing, restoring their prior enabled states afterward.
- Added source-level regression tests for child dialog wiring and all three guarded entry paths.
- Windows GUI reproduction is still required; this is not a stable release.
\n\n## 2.7.2.2 POS explicit invoice-save guard (experimental QA)\n\n- Added a fail-closed guard to SalesInvoiceDialog.accept(): parent invoice dialogs cannot return Accepted unless the invoice's own validation path explicitly authorizes it.\n- Only _validate_accept() authorizes parent acceptance after customer, item, and receipt validation.\n- Child SaleLineDialog acceptance does not set the parent authorization flag.\n- This targets the observed symptom directly; Windows GUI verification remains required.\n
## 2.7.3.2 - Export Branding & Logo Sizing QA Patch

- Standardized business-logo bounds in invoice PDF output (maximum 90 x 55 CSS pixels, aspect ratio preserved).
- Constrained Balance Sheet PDF logo to a compact 90 x 55 pixel box and reserved header space.
- Constrained Balance Sheet and general Reports Excel embedded logos to 90 x 55 pixels while preserving aspect ratio.
- Added the active business logo to general Reports PDF exports with the same bounded sizing.
- CSV exports remain image-free by design because CSV is a plain-text tabular format; existing data exports are retained.
- This is a source-level QA patch; Windows GUI export verification remains required.
