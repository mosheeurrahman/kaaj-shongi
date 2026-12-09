# Feature 1.3 · Booking Request & Cancellation Management

The FastAPI routes use the existing PostgreSQL schema. All timestamps are timezone-aware. Monetary amounts are decimal strings in JSON so clients can retain their exact values. The response bodies below show what clients can expect.

## Start the backend

From the repository root in PowerShell, use the backend virtual environment and a development database configured in the local backend `.env`.

```powershell
cd backend
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 1354
```

Open [Swagger UI on port 1354](http://127.0.0.1:1354/docs) and expand **Booking Request & Cancellation Management**.

## Authentication

All nine routes use the same FastAPI dependency, `require_booking_account`. This checkout has no shared sign-in validator, so the dependency returns a JSON `401` for every booking request. To enable authenticated access, connect it to the team's validated session or token and map that identity to a `BookingAccount` with the account role and database ID. The booking controllers enforce the required role and check ownership using both role and ID.

Send `Accept: application/json`. For a JSON body, also send `Content-Type: application/json`. Missing or invalid authentication returns `401`, a forbidden role or booking returns `403`, and a database failure returns `500`. Invalid inputs return `422` on routes that take input. Booking-specific routes return `404` for missing bookings.

## List assigned booking requests

**GET** `/api/bookings/requests`. An authenticated provider sees only their assigned requests ordered by newest creation time, then highest booking ID.

- **Inputs** — No path parameters or body. Optional query parameters are `status` (`pending`, `accepted`, `declined`, `cancelled`), `page` (default 1), and `limit` (default 10, maximum 100).
- **Headers** — `Accept: application/json` and provider authentication.
- **HTTP status codes** — 200, 401, 403, 422, 500.
- **Tables** — `bookings`, `customers`, `booking_items`.

**Example `200`**

```json
{
  "bookings": [
    {
      "booking_id": 101,
      "customer_id": 1,
      "customer_name": "Test Customer",
      "appointment_at": "2026-12-02T10:00:00Z",
      "service_address": "Development test address",
      "status": "pending",
      "service_count": 2,
      "subtotal": "200.00",
      "platform_fee": "20.00",
      "tax_amount": "10.00",
      "final_total": "230.00",
      "created_at": "2026-12-01T10:00:00Z"
    }
  ],
  "page": 1,
  "limit": 10,
  "total": 1,
  "total_pages": 1
}
```

**Example `403` for a customer making the request**

```json
{"detail": "Only providers can perform this booking operation."}
```

## Get booking details

**GET** `/api/bookings/{booking_id}`. The assigned provider or booking owner sees contact details, booked services, problem descriptions, attachment paths, and totals. The subtotal uses the agreed service prices stored on booking items.

- **Inputs** — Positive integer `booking_id` path parameter. No query parameters or body.
- **Headers** — `Accept: application/json` and authorized customer or provider authentication.
- **HTTP status codes** — 200, 401, 403, 404, 422, 500.
- **Tables** — `bookings`, `customers`, `providers`, `booking_items`, `services`.

**Example `200`**

```json
{
  "booking_id": 101,
  "customer": {"id": 1, "name": "Test Customer", "email": "customer@example.test", "phone_no": null},
  "provider": {"id": 1, "name": "Test Provider", "email": "provider@example.test", "phone_no": null},
  "appointment_at": "2026-12-02T10:00:00Z",
  "service_address": "Development test address",
  "status": "pending",
  "created_at": "2026-12-01T10:00:00Z",
  "services": [
    {"id": 1, "service_id": 10, "service_name": "Inspection", "agreed_price": "75.00", "problem_description": "Inspect the equipment.", "attachment_paths": ["test/inspection.jpg"]},
    {"id": 2, "service_id": 11, "service_name": "Repair", "agreed_price": "125.00", "problem_description": "Repair the faulty part.", "attachment_paths": []}
  ],
  "subtotal": "200.00",
  "platform_fee": "20.00",
  "tax_amount": "10.00",
  "final_total": "230.00"
}
```

**Example `404`**

```json
{"detail": "Booking not found."}
```

## Accept a pending booking

**PATCH** `/api/bookings/{booking_id}/accept`. The assigned provider can accept a future pending appointment. A provider row lock serializes acceptances, and the booking row is locked before checking its state. A second accepted booking at the same timestamp blocks the change.

- **Inputs** — Positive integer `booking_id` path parameter. No query parameters or body.
- **Headers** — `Accept: application/json` and assigned-provider authentication.
- **HTTP status codes** — 200, 401, 403, 404, 409, 422, 500.
- **Tables** — `providers`, `bookings`, `booking_status_history`.

**Example `200`**

```json
{"booking_id": 102, "status": "accepted"}
```

**Example `409`**

```json
{"detail": "You already have an accepted booking at that time."}
```

## Decline a pending booking

**PATCH** `/api/bookings/{booking_id}/decline`. The assigned provider can decline a pending booking using a reason containing at least one non-whitespace character.

- **Inputs** — Positive integer `booking_id` path parameter. No query parameters. JSON body `{"reason":"I am unavailable at the requested appointment time."}`.
- **Headers** — `Accept: application/json`, `Content-Type: application/json`, and assigned-provider authentication.
- **HTTP status codes** — 200, 401, 403, 404, 409, 422, 500.
- **Tables** — `bookings`, `booking_status_history`.

**Example `200`**

```json
{"booking_id": 103, "status": "declined", "reason": "I am unavailable at the requested appointment time."}
```

**Example `409`**

```json
{"detail": "Only pending bookings can be declined."}
```

## Cancel a pending or accepted booking

**PATCH** `/api/bookings/{booking_id}/cancel`. The booking owner or assigned provider can cancel a pending or accepted booking at least two hours before the appointment. The comparison uses the PostgreSQL clock after the booking lock is acquired. The history records the authenticated role.

- **Inputs** — Positive integer `booking_id` path parameter. No query parameters. JSON body `{"reason":"The appointment is no longer required."}`.
- **Headers** — `Accept: application/json`, `Content-Type: application/json`, and authorized customer or provider authentication.
- **HTTP status codes** — 200, 401, 403, 404, 409, 422, 500.
- **Tables** — `bookings`, `booking_status_history`.

**Example `200`**

```json
{"booking_id": 104, "status": "cancelled", "reason": "The appointment is no longer required."}
```

**Example `409`**

```json
{"detail": "Bookings must be cancelled at least two hours in advance."}
```

## Get booking status history

**GET** `/api/bookings/{booking_id}/history`. The booking owner or assigned provider sees the current status and stored events ordered by change time, then history ID. A booking with zero stored events has an empty history.

- **Inputs** — Positive integer `booking_id` path parameter. No query parameters or body.
- **Headers** — `Accept: application/json` and authorized customer or provider authentication.
- **HTTP status codes** — 200, 401, 403, 404, 422, 500.
- **Tables** — `bookings`, `booking_status_history`.

**Example `200`**

```json
{
  "booking_id": 105,
  "status": "accepted",
  "history": [
    {"id": 10, "status": "pending", "changed_by": "customer", "changed_at": "2026-12-01T09:55:00Z", "reason": null},
    {"id": 11, "status": "accepted", "changed_by": "provider", "changed_at": "2026-12-01T10:00:00Z", "reason": null}
  ]
}
```

**Example `403`**

```json
{"detail": "You do not have access to this booking."}
```

For each successful change, the status update and a single history insertion commit together. A rejected transition or failed history insertion leaves the booking unchanged. Declined and cancelled bookings are terminal.

## Summarize assigned bookings

**GET** `/api/bookings/summary`. A provider gets the total and a count for each status. An empty result has five zero counts.

- **Inputs** — No path parameters, query parameters, or body.
- **Headers** — `Accept: application/json` and provider authentication.
- **HTTP status codes** — 200, 401, 403, 500.
- **Table** — `bookings`.

**Example `200`**

```json
{"total":20,"pending":5,"accepted":8,"declined":3,"cancelled":4}
```

**Example `403`**

```json
{"detail":"Only providers can perform this booking operation."}
```

## List the current customer's bookings

**GET** `/api/bookings/my-bookings`. The customer sees their own bookings, provider names, booked services, and totals. A booking with multiple services appears once. Results sort by creation time descending, then booking ID descending.

- **Inputs** — No path parameters or body. Optional query parameters are `status` (`pending`, `accepted`, `declined`, `cancelled`), `page` (default 1), and `limit` (default 10, maximum 100).
- **Headers** — `Accept: application/json` and customer authentication.
- **HTTP status codes** — 200, 401, 403, 422, 500.
- **Tables** — `bookings`, `providers`, `booking_items`, `services`.

**Example `200`**

```json
{
  "page": 1,
  "limit": 10,
  "total": 1,
  "total_pages": 1,
  "bookings": [
    {
      "booking_id": 101,
      "provider_id": 1,
      "provider_name": "Test Provider",
      "appointment_at": "2026-12-02T10:00:00Z",
      "service_address": "Development test address",
      "services": [
        {"service_id": 10, "service_name": "Inspection", "agreed_price": "75.00"}
      ],
      "subtotal": "75.00",
      "platform_fee": "20.00",
      "tax_amount": "10.00",
      "final_total": "105.00",
      "status": "pending",
      "created_at": "2026-12-01T10:00:00Z"
    }
  ]
}
```

**Example `403`**

```json
{"detail":"Only customers can perform this booking operation."}
```

## Check cancellation eligibility

**GET** `/api/bookings/{booking_id}/cancellation-eligibility`. The booking owner or assigned provider sees the current policy decision. Pending and accepted bookings can be cancelled with at least 120 minutes remaining. `minutes_remaining` rounds down and is negative after the appointment. The PATCH endpoint rechecks eligibility under its booking lock before making any change.

- **Inputs** — Positive integer `booking_id` path parameter. No query parameters or body.
- **Headers** — `Accept: application/json` and customer or provider authentication.
- **HTTP status codes** — 200 (eligible or ineligible), 401, 403, 404, 422, 500.
- **Table** — `bookings`.

**Example eligible `200`**

```json
{
  "booking_id": 101,
  "status": "pending",
  "appointment_at": "2026-12-02T10:00:00Z",
  "can_cancel": true,
  "minutes_remaining": 180,
  "minimum_notice_minutes": 120,
  "reason": null
}
```

**Example ineligible `200`**

```json
{
  "booking_id": 106,
  "status": "accepted",
  "appointment_at": "2026-12-02T08:00:00Z",
  "can_cancel": false,
  "minutes_remaining": 60,
  "minimum_notice_minutes": 120,
  "reason": "Bookings must be cancelled at least two hours in advance."
}
```

**Example `404`**

```json
{"detail":"Booking not found."}
```

## Automated tests

From `backend`, install `tests/requirements.txt` into the existing environment. Set `BOOKING_TEST_DATABASE_URL` to a dedicated loopback PostgreSQL database whose name begins with `kaajshongi_test`. Each database test applies the existing migration in a fresh isolated schema and removes that schema afterwards. Without the URL, database tests skip and the HTTP-only cases still run.

```powershell
.\venv\Scripts\python.exe -m pip install -r tests/requirements.txt
.\venv\Scripts\python.exe -B -m pytest -o asyncio_default_fixture_loop_scope=function -p no:cacheprovider -q tests/test_booking_requests.py
```
