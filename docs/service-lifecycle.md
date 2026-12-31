# Feature 3.2 — Real-Time Service Lifecycle Tracking

```mermaid
stateDiagram-v2
    [*] --> Pending
    Pending --> Accepted
    Pending --> Declined
    Pending --> Cancelled
    Accepted --> OnTheWay: Within one hour of start or later, before final slot ends
    Accepted --> Cancelled
    OnTheWay --> InProgress: Scheduled start reached
    InProgress --> AwaitingOTP: Provider finishes work
    AwaitingOTP --> Completed: Provider verifies the customer's OTP
    AwaitingOTP --> Draft: Customer saves complaint
    Draft --> AwaitingOTP: Discard or expire
    Draft --> DisputeCheckout: Pause OTP
    DisputeCheckout --> AwaitingOTP: Confirmed unpaid closure
    DisputeCheckout --> Dispute: Confirmed Stripe payment
    Dispute --> Review: Provider responds or 48 hours elapse
    Review --> Completed: Admin selects no refund
    Review --> RefundPending: Admin selects partial or full refund
    RefundPending --> Completed: Stripe confirms refund
    Declined --> [*]
    Cancelled --> [*]
    Completed --> [*]
```

Customers can book any day from today through 30 days ahead in Asia/Dhaka. The four slots run from 09:00–11:00, 12:00–14:00, 15:00–17:00 and 18:00–20:00. Each future slot starts available unless a booking reserves it or the provider blocks it.

Providers use `PUT /api/booking-requests/schedule/slots` with `appointment_date`, `slot_number` and `is_available`. The server derives the provider from the session. False adds a row to `provider_slot_blocks` and true removes it. Providers can manage dates beyond the customer window. Started and reserved slots reject changes. Blocks create no booking events. Availability and daily schedule responses expose `blocked` and `is_elapsed`. The provider schedule includes `can_change`. Date-aware quotes check availability, and creation, rescheduling and acceptance recheck under the same provider lock as availability changes.

The existing reschedule flow can return an accepted booking to pending for provider approval. Cancellation and rescheduling retain their existing timing and ownership checks. `on_the_way`, `in_progress`, `awaiting_otp`, and `completed` continue to reserve the original appointment slots. Google Calendar event times come from those slots. Actual service timestamps are recorded separately.

## API

The HTTP endpoints use the existing bearer access token. A missing or invalid session returns `401`. The progress snapshot returns `404` for either an unknown booking or one the caller cannot view. Writes require the assigned provider. An invalid lifecycle transition or an early start returns `409` with a reason. Invalid input returns `422`.

| Method and path under `/api/booking-requests` | Access and response |
| --- | --- |
| `GET /active?page=1&limit=10` | Provider only. Paginated assigned bookings in `accepted`, `on_the_way`, `in_progress`, or `awaiting_otp`, with customer name, appointment details, status, and available progress action or a blocking reason. Limit 1–100. |
| `GET /{booking_id}/progress` | Booking customer or assigned provider. Status, scheduled date and slots, schedule revision, actual start/completion, final whole-second duration when available, and ordered activities. The assigned provider also receives action eligibility evaluated against database time. |
| `PATCH /{booking_id}/progress` | Assigned provider. Body `{"status":"on_the_way"}` or `{"status":"in_progress"}`. Success returns the booking ID and new status. OTP verification handles completion. |
| `GET /notifications?limit=20` | Customer only. Recent provider and administrator status events for that customer's bookings. Limit 1–100. IDs are derived from history and match the status activity IDs. |

The activity list includes status changes and reschedule entries. Legacy status rows may have a null `previous_status`. History, execution timestamps, and the current booking status are written in a single transaction and read together in the progress snapshot.

## Live updates and frontend

Open `ws://localhost:5000/api/booking-requests/{booking_id}/progress/stream` locally. Use `wss://` in production. The browser origin must be in the backend `FRONTEND_URL` list. Within five seconds of connecting, send `{"type":"authenticate","access_token":"<access token>"}`. Keep the token out of the URL. The server uses the HTTP token and database-session verifier, then checks booking participation before returning data.

The server sends `{"type":"booking_progress","data":{...}}`, where `data` matches the HTTP progress snapshot. It checks committed data and authorization every three seconds. A changed payload produces a new snapshot and an unchanged payload produces a `{"type":"heartbeat"}` frame. A revoked session loses access on the next check. Sessions and database connections are released between checks. A reconnect receives a fresh snapshot. Code `1008` indicates a policy or authorization rejection and `1011` indicates that the stream encountered a server error.

Both booking detail screens reload pricing and appointment details together when the schedule revision changes. The provider dashboard keeps the service catalog alongside a separate Active Bookings panel. Only server-advertised progress actions are shown. My Bookings refreshes its cards when a provider notification arrives and polls for changes made elsewhere. A stalled stream switches to HTTP fallback and reconnects with backoff. A booking detail page requests access-token renewal before expiry and reconnects with the renewed token. A confirmed authorization failure clears the affected view.

Google Calendar can sync confirmed appointments through Completed. Bulk sync covers appointments scheduled from today plus services still in progress. Enable past appointments to manually restore earlier completed events. Calendar operations for the same booking are serialized across workers. If Google cannot confirm deletion, Sync Appointments retries it using the retained event mapping.

Use an HTTPS API URL in `VITE_API_URL` for the deployed frontend. The frontend derives the WebSocket URL from it. Configure the backend proxy to allow WebSocket upgrades. A continuous socket uses timed database reads, so deployment capacity should be checked before increasing usage.

## Database deployment

Migration `007_service_lifecycle.sql` has not been applied as part of this work. Apply migrations `001` through `006` in order before `007`. Migration `007` replaces the two booking status checks, adds actor and previous-status fields and a status event sequence, prevents duplicate service-progress history, adds execution records and the activity view, and expands the reservation index. Apply it before deploying the revised booking writers.

`007` expects the autogenerated checks `bookings_status_check` and `booking_status_history_status_check` from migration `001`, and `idx_bookings_provider_schedule` from migration `003`. Verify those names, validate the fields and timestamps in existing schedule-history entries, and confirm the backend role can use the new history sequence and activity view. Back up the database and coordinate a write pause for the migration and backend cutover. Once bookings use the new states, returning to the old constraints requires a data-preserving rollback plan.

After separate database approval, from the repository root in PowerShell, using a PostgreSQL connection string in `PSQL_DATABASE_URL`:

```powershell
psql --dbname "$env:PSQL_DATABASE_URL" --set ON_ERROR_STOP=1 --file "database/migrations/007_service_lifecycle.sql"
```

Use a regular PostgreSQL connection string for `psql`. The FastAPI `DATABASE_URL` may use the SQLAlchemy `postgresql+asyncpg` form. Set the backend's existing environment variables from `backend/.env.example` and set `FRONTEND_URL` to the frontend origin before starting the app.

## Stripe Sandbox payment verification

`POST /api/payments/stripe/webhook` accepts signed Stripe Sandbox snapshot events. A paid Checkout Session updates the saved transaction and payment status. Expired Checkout Sessions release the pending attempt so customers can start another session. A declined card is recorded against the existing attempt, which stays available for a retry in Stripe Checkout.

Use the same backend port for FastAPI, the frontend's `VITE_API_URL`, and Stripe CLI forwarding. The sample setup below uses port `5000`. If your local backend runs on `5001`, use `5001` in both the frontend URL and the listener command. Set `STRIPE_WEBHOOK_SECRET` in `backend/.env` to the listener's signing secret and restart FastAPI after changing it.

```powershell
stripe listen --events checkout.session.completed,checkout.session.expired,payment_intent.payment_failed,refund.created,refund.updated,refund.failed --forward-to http://localhost:5000/api/payments/stripe/webhook
```

The provider starts and finishes the work before payment. Finishing moves the booking to `awaiting_otp` and sends the customer a code. The provider's successful verification records the OTP and moves the booking to `completed` in the same transaction. The customer can then open Checkout. The booking stays `completed` while its separate payment status goes from `unpaid` to `pending` to `paid`.

1. Call `GET /api/payments/bookings/{booking_id}/summary` and then `POST /api/payments/bookings/{booking_id}/checkout-session` as the customer. Redirect to the returned `checkout_url`. When the customer returns from Stripe, refresh the summary to read the saved payment status.
2. Call `POST /api/payments/bookings/{booking_id}/checkout-session/cancel` with the returned `checkout_session_id` to close an open Checkout Session. Once Stripe confirms expiration, the payment returns to `unpaid` and the customer can start a new session. A card decline inside Stripe Checkout can be retried within the same session.
3. Customers can read refund history at `GET /api/payments/bookings/{booking_id}/refund-requests`. New refunds require a paid dispute before completion.
4. As an admin, list requests with `GET /api/admin/refund-requests?status=pending`. Send `{"decision":"approve"}` or `{"decision":"reject"}` to `PATCH /api/admin/refund-requests/{request_id}/review`. Send `POST /api/admin/refund-requests/{request_id}/process` to process an approved request. A pending Stripe refund leaves the payment `paid` until Stripe confirms success. If Stripe reports a definitive failure, the request shows `failed` and the admin can retry.
5. As a customer or provider, use `GET /api/payments/transactions?page=1&limit=20` to see checkout and refund attempts for your bookings. It includes references, statuses, and the count of signed card declines observed for each session.

If a customer returns from Stripe before the webhook arrives, **Check payment status** calls `POST /api/payments/bookings/{booking_id}/checkout-session/check`. For a finished Checkout Session, FastAPI looks for the original event using its Stripe Sandbox key and processes it with the same duplicate protection as the webhook. If Stripe no longer returns the event, check it in the Stripe Dashboard and redeliver it if available. An old reservation without a Stripe session ID requires operator review before starting another payment.

The checkout flow requires migrations `011_booking_payments.sql` and `012_checkout_cancellation.sql`, applied in filename order.

## Dispute settlement

Apply and commit migration 016 before running 017. Confirm there are no open legacy disputes before switching writers. Access to the private `problem_image` bucket must be restricted to the backend. Deny direct client reads, listing and signing of `provider-responses/` objects.

Under `/api/booking-requests/{booking_id}`, the owning customer posts multipart `description` and optionally one `files` image to `/dispute-intents`. Read `/dispute-intents/current`, discard a draft with DELETE on `/dispute-intents/{intent_id}`, or POST to its `/checkout` endpoint. Drafts expire after 24 hours. An open session holds OTP verification until confirmed payment or confirmed unpaid closure. A provider posts multipart `explanation` and optionally one image to `/disputes/{dispute_id}/response`. Only the provider and administrators can read the explanation and image.

After review begins, the administrator submits `no_refund`, `partial_refund` or `full_refund` and a public resolution note. Supply integer `amount_poisha` for partial refunds only. The limit is the original service subtotal less the commission frozen at checkout. The approved refund is attempted after the decision commits. Retry unresolved attempts from Admin Refunds. An unknown Stripe result beyond the idempotency window requires manual reconciliation before further charges or refunds.

## Invoice PDF and email worker

Apply `015_invoices.sql` before running the backend with invoice creation. A verified payment for a completed booking creates a pending invoice. Install the pinned PDF renderer from the repository root, then start the web service from the backend directory.

```powershell
npm ci --prefix backend/invoice_pdf
Set-Location backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 5000
```

FastAPI runs the durable queue during its lifespan. Use the standalone command with `--once` for isolated checks. Install the PDF renderer alongside the backend. Configure `BREVO_API_KEY`, `BREVO_SENDER_EMAIL`, and `BREVO_SENDER_NAME` for OTP, invoice and dispute email. Keep `OTP_HASH_SECRET` independent. Uncertain sends require review before resending.

### Customer invoice API

Use the customer's access token for each request.

| Request | Result |
| --- | --- |
| `GET /api/invoices?page=1&limit=20` | Invoice history, with PDF status, latest email status, and `has_more` for pagination. |
| `GET /api/invoices?booking_id={booking_id}&limit=1` | Looks up the signed-in customer's invoice for one booking. Returns an empty list if the invoice is unavailable. |
| `GET /api/invoices/{invoice_id}` | The saved invoice snapshot, including service lines, amounts in poisha, and the Stripe payment reference. |
| `GET /api/invoices/{invoice_id}/pdf` | The saved file as a PDF attachment. Returns `409` while the PDF is unavailable. |
| `POST /api/invoices/{invoice_id}/resend` | Queues a copy to the customer's current account email and returns `202` with the email attempt ID. |

Resend takes no request body. An active email attempt returns `409`. A request within the one-minute cooldown returns `429` with `Retry-After`. An invoice outside the customer's account returns `404`.

## Provider earnings API

Apply `014_provider_earnings.sql` after migration 013 and before starting the backend with Feature 4.2. Pause checkout and refund writers during the upgrade so the backfill and the new event handlers cover every confirmation. Historical earnings are backfilled at 0% provider commission, using the category assignments available during migration. Set `PROVIDER_COMMISSION_BPS` to configure the rate for new earnings. For example, `500` applies a 5% provider commission. The default is `0`.

All endpoints under `/api/provider/earnings` require a provider account. Monetary fields use whole poisha in BDT and represent simulated payments.

| GET path | Response |
| --- | --- |
| `/summary` | Lifetime and filtered amounts, paid completed-job counts, average net earnings per paid completed job, and the filtered count of all completed jobs |
| `/series?period=day` | Earnings grouped by `day`, `week`, or `month` for periods with activity. Weeks start on Monday. |
| `/categories?limit=10` | Categories ranked by net earnings, with gross, commission, refund, and job counts |
| `/history?page=1&limit=20` | Paginated booking earnings, payment status, and checkout and refund references |
| `/jobs/{booking_id}` | Earnings breakdown by category and the original customer charge, including tax and checkout fee |
| `/export` | CSV download of all matching history rows |

The summary, series, categories, history, and CSV accept optional `start_date` and `end_date` values in `YYYY-MM-DD` and a `category_id` UUID. Dates are inclusive in Asia/Dhaka. Normal earnings use payment confirmation time. Disputed earnings use final settlement time. The completed job count uses completion time. A category filter returns only that category's portion of each booking's earnings.

Gross earnings are the service subtotal. Commission is calculated on that subtotal. A successful full refund reverses the original gross less commission, shown as `refund_poisha`, so the booking contributes zero net earnings. The refund adjusts the earnings recognition period while history exposes the refund confirmation date. Refunded bookings still count as paid completed jobs for the average.

## Run and verify

After the migration is applied in an approved environment, use the existing backend environment and run the frontend with its configured API URL:

```powershell
# In backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 5000

# In frontend
npm run dev
```

Unit tests use mock transactions. To include settlement integration tests, set `SETTLEMENT_TEST_DATABASE_URL` to a fully migrated disposable `kaaj_test` database using an asyncpg Unix socket under `/tmp/`. The suite commits fixture data and processes the local queues. Set `EARNINGS_TEST_DATABASE_URL` to the same database for earnings query coverage.

```powershell
# In backend
python -B -m unittest discover -s tests -v

# In frontend
node --test tests/bookingLifecycle.test.js
npm run lint
npm run build
```

For a live smoke check, open the same accepted booking in separate customer and provider sessions. Mark the provider On the Way and start the job at the scheduled time. Finish work and confirm Checkout is blocked while the booking is `awaiting_otp`. Verify the customer's OTP, open Checkout as the customer, and complete a Sandbox payment. Check that the webhook updates the payment to `paid` and the booking remains `completed`. Reconnect a detail page and confirm it shows the latest state without duplicate activity. Check that an unrelated account cannot load the progress endpoint or subscribe.
