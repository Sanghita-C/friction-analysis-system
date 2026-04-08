# QuickBooks Bills — Product Documentation

**Product Area:** Accounts Payable  
**Version:** 1.0  
**Last Updated:** April 2026  
**Audience:** Product, Business Stakeholders, Demo Teams  
**Repository:** [Sanghita-C/quickbooks-mockup](https://github.com/Sanghita-C/quickbooks-mockup)  

---

## Overview

QuickBooks Bills is a streamlined accounts payable product that helps small and mid-sized businesses manage what they owe to their vendors. It gives finance teams a single place to track incoming bills, understand outstanding obligations, and execute payments — reducing the risk of missed payments, strained vendor relationships, and cash flow surprises.

The product covers three core entities that mirror how real-world payables work:

- **Vendors** — the companies or individuals a business pays
- **Bills** — invoices received from vendors that need to be paid
- **Payments** — the actual money going out against those bills

---

## Who Is This For

| User | Need |
|---|---|
| Business Owner / Finance Lead | Know what is owed, to whom, and by when |
| Accounts Payable Clerk | Enter bills, schedule payments, track statuses |
| Accountant / Controller | Audit payment history, understand cash obligations |

---

## Core Flows

### Flow 1 — Vendor Management

#### What It Is
Before a business can pay anyone, they need to know who they are paying. The Vendor module is the master record for all payees — think of it as a contacts book specifically for accounts payable.

#### Why It Matters
Without a clean vendor registry, bills become orphaned records. Payments can't be reconciled. Audit trails break down. Vendor data is foundational — every bill and every payment traces back to a vendor.

#### Happy Path

1. Finance team receives a new invoice from a supplier they haven't worked with before.
2. They navigate to **Vendors → Add Vendor**.
3. They enter:
   - **Vendor Name** *(required)* — the company or person being paid
   - **Email** — for remittance advice and communication
   - **Phone** — for dispute resolution
   - **Account Number** — the vendor's reference number for this business relationship
   - **Address** — for check payments or compliance records
4. Vendor is created and appears in the vendor list immediately.
5. They can now create bills against this vendor.

#### Business Criticality: HIGH
Vendors are the root entity. No vendor = no bill = no payment. Incomplete vendor data (missing email, account number) can cause payment failures downstream, rejected ACH transfers, or compliance gaps during audits.

---

### Flow 2 — Bill Entry & Tracking

#### What It Is
A bill represents an obligation — money this business owes a vendor for goods or services received. The Bills module is where that obligation is captured, tracked, and managed through its lifecycle.

#### Why It Matters
Untracked bills mean missed due dates, late fees, and damaged vendor relationships. For businesses with high invoice volume, a structured bill register is the difference between controlled payables and financial chaos.

#### Bill Lifecycle

```
open  →  partial  →  paid
  ↘
  overdue  →  partial  →  paid
```

| Status | Meaning | Business Implication |
|---|---|---|
| **Open** | Bill received, not yet paid | Normal — within payment window |
| **Overdue** | Due date passed, unpaid | Risk — potential late fees, vendor escalation |
| **Partial** | Payment made but balance remains | Active — further payment needed |
| **Paid** | Fully settled | Closed — no action required |

#### Happy Path

1. Business receives an invoice from a vendor.
2. AP clerk goes to **Bills → New Bill**.
3. They enter:
   - **Vendor** *(required)* — selected from the vendor registry
   - **Amount** *(required)* — the total invoice value
   - **Bill Date** *(required)* — when the invoice was issued
   - **Due Date** *(required)* — payment deadline from the vendor
   - **Bill Number** *(optional)* — the vendor's invoice number for cross-referencing
   - **Category** *(optional)* — expense type (e.g., Office Supplies, Software, Utilities)
   - **Memo** *(optional)* — internal notes for context
4. Bill is created with status **Open** and full amount shown as outstanding balance.
5. The bill appears in the Bills List with a due date, enabling the team to prioritize.
6. As the due date approaches, the dashboard highlights urgency.
7. If the due date passes unpaid, status automatically becomes **Overdue**.

#### Summary Dashboard
At the top of the Bills page, finance leadership gets an at-a-glance view:
- **Total Open** — how much money is owed and not yet due
- **Total Overdue** — how much is past due (high urgency)
- **Paid This Period** — cash already out the door

This three-number summary answers the most critical daily question for AP teams: *"What do we owe and how urgent is it?"*

#### Business Criticality: HIGH
Bills are the operational heartbeat of accounts payable. Missing a bill entry means missing a payment. Incorrect amounts mean reconciliation failures. The due date and overdue status are direct inputs into cash flow planning.

---

### Flow 3 — Payment Execution

#### What It Is
A payment is the action that settles a bill — partially or in full. The Payments module tracks what was paid, when, how, and against which bill, creating a complete audit trail.

#### Why It Matters
Payments are where cash actually moves. For auditors, every payment needs a paper trail: which bill does it settle, who authorized it, when was it sent, by what method. For finance teams, payment status determines whether a vendor relationship is in good standing.

#### Payment Methods Supported

| Method | Use Case |
|---|---|
| **ACH** | Standard electronic bank transfer — most common for recurring vendors |
| **Check** | For vendors who don't accept electronic payments |
| **Credit Card** | For fast payments or when float is needed |

#### Happy Path — Single Bill Payment

1. AP clerk opens a specific bill.
2. They click **Pay Bill**.
3. They enter:
   - **Amount** *(required)* — can be full or partial
   - **Payment Date** *(required)* — when to execute (defaults to today)
   - **Payment Method** *(required)* — ACH, Check, or Credit Card
4. Payment is created with status **Scheduled**.
5. The bill's outstanding balance is reduced immediately.
6. If the payment covers the full balance → Bill becomes **Paid**.
7. If the payment is partial → Bill becomes **Partial**, showing remaining balance.
8. The payment appears in the Payment History tab on the bill detail page.

#### Happy Path — Bulk Payment (Pay Multiple Bills)

1. AP clerk goes to the Bills List.
2. They use checkboxes to select multiple open or overdue bills.
3. A **Pay Selected** summary appears showing total amount to be paid.
4. They choose a single Payment Date and Payment Method for the batch.
5. Individual payment records are created for each selected bill.
6. Each bill's status updates independently based on the payment amount.

This bulk flow is critical for end-of-month payables runs where dozens of vendor invoices are settled at once.

#### Payment Status Lifecycle

```
scheduled  →  completed
           ↘  cancelled
```

| Status | Meaning |
|---|---|
| **Scheduled** | Payment authorized, queued for execution |
| **Completed** | Payment processed and settled |
| **Cancelled** | Payment voided before execution |

#### Business Criticality: CRITICAL
Payments represent real money movement. Errors here — wrong amounts, wrong vendors, duplicate payments — have direct financial consequences. The scheduled/completed distinction also matters for cash flow forecasting: scheduled payments are committed obligations even if cash hasn't moved yet.

---

## Cross-Flow: The End-to-End Payables Journey

Below is the complete journey from receiving a vendor invoice to a fully settled payment:

```
1. Vendor sends invoice
        ↓
2. AP clerk creates Vendor record (if new)
        ↓
3. AP clerk creates Bill — status: Open
        ↓
4. Finance reviews Bills dashboard — sees outstanding balances
        ↓
5. AP clerk schedules Payment — bill status → Partial or Paid
        ↓
6. Payment executes — bill fully settled
        ↓
7. Audit trail available: bill + payment history on record
```

---

## Key Business Rules

| Rule | Reason |
|---|---|
| A bill must have a vendor | Payments need a payee — orphan bills cannot be reconciled |
| A payment must reference a bill | Prevents untracked disbursements |
| Partial payments are allowed | Reflects real-world vendor agreements (installment payments, disputes) |
| Bill status updates automatically on payment | Reduces manual data entry errors |
| Overdue status is system-driven by due date | Ensures AP team can't accidentally miss escalation signals |
| Payment history is immutable once recorded | Supports audit integrity |

---

## What "Good" Looks Like (Success Metrics)

| Metric | Target Behavior |
|---|---|
| Overdue bill count | Trending toward zero — team is paying on time |
| Open balance age | Bills cleared within payment terms |
| Error rate on vendor creation | Low — complete vendor data entered upfront |
| Partial payments | Should eventually resolve to Paid — no bills stuck in Partial indefinitely |

---

## Demo Scenarios

### Scenario A — New Vendor Onboarding + First Bill
> "A new supplier just sent us their first invoice."

1. Create vendor: *Acme Office Supplies*, email, phone, account number
2. Create bill: $2,400, due in 15 days, category: Office Supplies
3. Show the bill appearing in the Open tab with due date
4. Show the summary dashboard update

**Highlights:** Vendor registry, bill creation, real-time dashboard

---

### Scenario B — Overdue Bill Recovery
> "We missed a payment last month. How do we handle it?"

1. Show a bill with Overdue status (red badge)
2. Open the bill detail — show the outstanding balance
3. Schedule a full ACH payment
4. Show bill status change to Paid
5. Show payment in Payment History

**Highlights:** Overdue visibility, payment execution, status lifecycle, audit trail

---

### Scenario C — Partial Payment Negotiation
> "The vendor agreed to let us pay in two installments."

1. Open an open bill for $5,000
2. Schedule a payment for $2,500 — bill becomes Partial
3. Show the remaining balance ($2,500) on the bill
4. At a later date, schedule the second $2,500 — bill becomes Paid

**Highlights:** Partial payment support, running balance, payment history per bill

---

### Scenario D — End-of-Month Payables Run
> "It's the 30th. Let's clear everything that's due."

1. Go to Bills List, filter by Open + Overdue
2. Select all eligible bills using checkboxes
3. Schedule bulk payment — ACH, today's date
4. Show all bills flipping to Paid simultaneously

**Highlights:** Bulk payment, efficiency at scale, AP workflow

---

## Funnel Reference (Canonical Strings)

> **RAG / analytics note:** The strings in this section are the single source of truth for `funnel_name` and `funnel_step` values used in clickstream instrumentation, analytics queries, and automated lookups. Always use the exact strings shown in `code` format — no paraphrasing, no synonyms, no alternate casing. A query for a funnel name or funnel step must always resolve to the same literal string.

---

### Funnel: `vendor_onboarding`

**Funnel name (exact string):** `vendor_onboarding`  
**Description:** The end-to-end flow a user follows to add a new vendor to the system.

#### Happy Path Steps

| Step # | Funnel Step (exact string) | Description |
|---|---|---|
| 1 | `vendor_list_viewed` | User lands on the Vendors list page |
| 2 | `vendor_add_button_clicked` | User clicks the Add Vendor button |
| 3 | `vendor_form_viewed` | User sees the New Vendor form |
| 4 | `vendor_field_changed` | User edits a field on the form (fires per field on blur) |
| 5 | `vendor_form_submitted` | User clicks Save Vendor |
| 6 | `vendor_create_success` | Vendor record is created successfully |

#### Error / Exit Steps

| Step | Funnel Step (exact string) | Description |
|---|---|---|
| E1 | `vendor_form_validation_error` | Client-side validation failed on one or more fields |
| E2 | `vendor_create_error` | API returned an error on vendor creation |
| E3 | `vendor_form_cancelled` | User clicked Cancel and abandoned the form |

#### Funnel Step Sequence (canonical order)

```
vendor_list_viewed
  → vendor_add_button_clicked
    → vendor_form_viewed
      → vendor_field_changed (repeats per field)
        → vendor_form_submitted
          → vendor_create_success   ✓ happy path end
          → vendor_form_validation_error  → (user corrects) → vendor_form_submitted
          → vendor_create_error           → (user retries)  → vendor_form_submitted
          → vendor_form_cancelled   ✗ exit
```

---

### Funnel: `bill_creation`

**Funnel name (exact string):** `bill_creation`  
**Description:** The flow a user follows to enter a new bill against an existing vendor.

#### Happy Path Steps

| Step # | Funnel Step (exact string) | Description |
|---|---|---|
| 1 | `bill_list_viewed` | User lands on the Bills list page |
| 2 | `bill_add_button_clicked` | User clicks New Bill |
| 3 | `bill_form_viewed` | User sees the New Bill form |
| 4 | `bill_field_changed` | User edits a field on the form (fires per field on blur) |
| 5 | `bill_form_submitted` | User clicks Save Bill |
| 6 | `bill_create_success` | Bill record is created successfully |

#### Error / Exit Steps

| Step | Funnel Step (exact string) | Description |
|---|---|---|
| E1 | `bill_form_validation_error` | Client-side validation failed on one or more fields |
| E2 | `bill_create_error` | API returned an error on bill creation |
| E3 | `bill_form_cancelled` | User clicked Cancel and abandoned the form |

---

### Funnel: `payment_execution`

**Funnel name (exact string):** `payment_execution`  
**Description:** The flow a user follows to record a payment against an existing bill.

#### Happy Path Steps

| Step # | Funnel Step (exact string) | Description |
|---|---|---|
| 1 | `bill_detail_viewed` | User opens the detail page for a specific bill |
| 2 | `pay_bill_button_clicked` | User clicks Pay Bill |
| 3 | `payment_form_viewed` | User sees the payment entry form |
| 4 | `payment_field_changed` | User edits a field on the form (fires per field on blur) |
| 5 | `payment_form_submitted` | User clicks Confirm Payment |
| 6 | `payment_create_success` | Payment record is created and bill status updated |

#### Error / Exit Steps

| Step | Funnel Step (exact string) | Description |
|---|---|---|
| E1 | `payment_form_validation_error` | Client-side validation failed on one or more fields |
| E2 | `payment_create_error` | API returned an error on payment creation |
| E3 | `payment_form_cancelled` | User clicked Cancel and abandoned the form |

---

### Canonical String Index

All valid `funnel_name` values:

| Funnel Name (exact string) | Human Label |
|---|---|
| `vendor_onboarding` | Vendor Management — Add Vendor flow |
| `bill_creation` | Bill Entry — New Bill flow |
| `payment_execution` | Payment Execution — Pay Bill flow |

All valid `funnel_step` values across all funnels:

| Funnel Step (exact string) | Funnel |
|---|---|
| `vendor_list_viewed` | `vendor_onboarding` |
| `vendor_add_button_clicked` | `vendor_onboarding` |
| `vendor_form_viewed` | `vendor_onboarding` |
| `vendor_field_changed` | `vendor_onboarding` |
| `vendor_form_submitted` | `vendor_onboarding` |
| `vendor_create_success` | `vendor_onboarding` |
| `vendor_form_validation_error` | `vendor_onboarding` |
| `vendor_create_error` | `vendor_onboarding` |
| `vendor_form_cancelled` | `vendor_onboarding` |
| `bill_list_viewed` | `bill_creation` |
| `bill_add_button_clicked` | `bill_creation` |
| `bill_form_viewed` | `bill_creation` |
| `bill_field_changed` | `bill_creation` |
| `bill_form_submitted` | `bill_creation` |
| `bill_create_success` | `bill_creation` |
| `bill_form_validation_error` | `bill_creation` |
| `bill_create_error` | `bill_creation` |
| `bill_form_cancelled` | `bill_creation` |
| `bill_detail_viewed` | `payment_execution` |
| `pay_bill_button_clicked` | `payment_execution` |
| `payment_form_viewed` | `payment_execution` |
| `payment_field_changed` | `payment_execution` |
| `payment_form_submitted` | `payment_execution` |
| `payment_create_success` | `payment_execution` |
| `payment_form_validation_error` | `payment_execution` |
| `payment_create_error` | `payment_execution` |
| `payment_form_cancelled` | `payment_execution` |

---

## Out of Scope (Version 1.0)

- Vendor approval workflows
- Payment authorization / dual-control
- Bank account integration / actual payment execution
- Recurring bills / auto-pay
- Bill attachments / PDF uploads
- Currency conversion
- Tax line items

These are natural next investments as the product matures.
