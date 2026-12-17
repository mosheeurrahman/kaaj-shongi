# Feature 3.2 — Real-Time Service Lifecycle Tracking

```mermaid
stateDiagram-v2
    [*] --> Pending
    Pending --> Accepted
    Pending --> Declined
    Pending --> Cancelled
    Accepted --> OnTheWay
    Accepted --> Cancelled
    OnTheWay --> InProgress: Scheduled start reached and payment confirmed
    InProgress --> Completed
    Declined --> [*]
    Cancelled --> [*]
    Completed --> [*]
```

The existing reschedule flow can return an accepted booking to pending for provider approval. Cancellation and rescheduling retain their existing timing and ownership checks. `on_the_way`, `in_progress`, and `completed` continue to reserve the original appointment slots. Google Calendar event times come from those slots. Actual service timestamps are recorded separately.

## API

The HTTP endpoints use the existing bearer access token. A missing or invalid session returns `401`. The progress snapshot returns `404` for either an unknown booking or one the caller cannot view. Writes require the assigned provider. An invalid lifecycle transition, an early start, or an unconfirmed payment returns `409` with a reason. Invalid input returns `422`.

| Method and path under `/api/booking-requests` | Access and response |
| --- | --- |
| `GET /active?page=1&limit=10` | Provider only. Paginated assigned bookings in `accepted`, `on_the_way`, or `in_progress`, with customer name, appointment details, status, and available progress action or a blocking reason. Limit 1–100. |
| `GET /{booking_id}/progress` | Booking customer or assigned provider. Status, scheduled date and slots, schedule revision, actual start/completion, final whole-second duration when available, and ordered activities. The assigned provider also receives action eligibility evaluated against database time. |
| `PATCH /{booking_id}/progress` | Assigned provider. Body `{"status":"on_the_way"}`, `{"status":"in_progress"}`, or `{"status":"completed"}`. Success returns the booking ID and new status. Other body fields are rejected. |
| `GET /notifications?limit=20` | Customer only. Recent provider-authored status events for that customer's bookings. Limit 1–100. IDs are derived from history and match the status activity IDs. |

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

## Member 1 payment handoff

The integration point is `app.services.service_payment_verification.verify_service_payment(booking_id)`. It currently returns `None`, so **Start service remains blocked**. Member 1 should supply a trusted backend lookup that returns `True` only for a verified successful payment for this exact booking, `False` for a known unsuccessful or unpaid booking, and `None` when verification is unavailable. The PATCH body carries the requested booking status only.

The start transition checks the scheduled time and calls the verifier while holding the existing booking and provider locks. The verifier should read trusted local backend payment state without writing to or locking those same rows from another connection. Stripe calls or other external network work must happen outside that transaction, for example when Member 1 records the payment outcome. Coordinate transaction ordering if a refund can race a service start. Pulling verified state into this boundary is Member 1's work.

## Run and verify

After the migration is applied in an approved environment, use the existing backend environment and run the frontend with its configured API URL:

```powershell
# In backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 5000

# In frontend
npm run dev
```

The automated suite uses mock transactions and sessions. No database is needed:

```powershell
# In backend
python -B -m unittest discover -s tests -v

# In frontend
node --test tests/bookingLifecycle.test.js
npm run lint
npm run build
```

For a live smoke check, open the same accepted booking in separate customer and provider sessions. Mark the provider On the Way and confirm the customer's timeline and notices update. Reconnect a detail page and confirm it shows the latest state without duplicate activity. Check that an unrelated account cannot load the progress endpoint or subscribe. Verify a cancelled booking's existing calendar and scheduling behavior separately. Actual start and completion in a live environment require Member 1's verifier. Tests simulate its result in memory; they cannot verify the deployed PostgreSQL schema, locking, or production proxy configuration.
