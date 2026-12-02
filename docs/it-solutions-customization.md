# Clarity CRM for IT Solutions & Software Distribution

Clarity CRM now supports solution-sales opportunities without removing its general CRM capabilities.

## Opportunity metadata

Each opportunity can capture:

- **Solution type:** hardware, software licensing, cloud, cybersecurity, managed services, AMC/support, tender/RFP, or professional services.
- **OEM/vendor** and **SKU/product bundle** reference.
- **Licence or device seats** and contract term.
- **Renewal date** for subscriptions, licence true-ups, warranties, and AMC.
- **Tender deadline** for RFP/bid tracking.
- **Quote reference** and expected **gross-margin percentage**.

The Pipeline page is now the **Solution pipeline**. Its create-deal form records this metadata, and cards surface the solution category, OEM, SKU, seat count, renewal date, tender deadline, and existing AI risk state.

## API

`POST` and `PATCH /api/v1/opportunities` accept the new optional metadata.

`GET /api/v1/opportunities` supports:

- `solution_type`
- `oem_vendor` (partial match)

## Migration

Apply `0016_it_solution_fields`:

```powershell
cd backend
.\venv\Scripts\python.exe -m alembic upgrade head
```

## Recommended next increments

1. OEM catalogue, pricing, distributor cost, and quote-version tables.
2. Asset serial number, warranty, install-base, and AMC entitlement records.
3. Tender/RFP checklist, BOQ, compliance matrix, and document approval workflow.
4. Renewal calendar and automated 120/90/60/30-day alerts.
5. Product-specific AI scoring: renewal urgency, tender deadline, margin, inventory availability, and vendor lead time.
