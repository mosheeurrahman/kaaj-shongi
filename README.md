<div align="center">
  <img src="frontend/public/KaajShongi_logo.png" width="148" alt="KaajShongi logo">
  <h1>KaajShongi</h1>
  <p><strong>Find a nearby professional in Bangladesh, book several services in one visit, and follow the job from the first request to the final invoice.</strong></p>
  <p><a href="https://kaajshongi.vercel.app/"><strong>Explore the live demo</strong></a> · <a href="https://trackodex.onrender.com/docs">Swagger UI</a> · <a href="#local-setup">Run locally</a></p>
  <p>
    <img alt="React 19" src="https://img.shields.io/badge/React-19-28634F?logo=react&amp;logoColor=white">
    <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-205044?logo=fastapi&amp;logoColor=white">
    <img alt="PostgreSQL" src="https://img.shields.io/badge/PostgreSQL-28634F?logo=postgresql&amp;logoColor=white">
    <img alt="Stripe Sandbox" src="https://img.shields.io/badge/Stripe-Sandbox-205044?logo=stripe&amp;logoColor=white">
  </p>
</div>

Finding an electrician is only part of arranging a visit. A customer also needs to know who works nearby, what several repairs will cost together and whether the same person is free for the whole appointment. KaajShongi keeps those decisions, the conversation and the record of work attached to one booking.

Four developers built this university project across four modules. **All payments, refunds and subscription purchases use Stripe Sandbox.** No money changes hands.

| Portal | What the user controls |
| --- | --- |
| Customer · `/customer/home` | Set a search location, compare providers, request a visit, track progress, confirm or dispute the work, pay and review. |
| Provider · `/provider/dashboard` | Publish services, manage availability, answer requests, update progress, submit completion codes and inspect earnings. |
| Admin · `/admin/dashboard` | Review private documents, decide disputes and follow refunds through processing or recovery. |

[Showcase](#showcase) · [16 features](#feature-map) · [Engineering](#engineering-decisions) · [Architecture](#architecture) · [Data model](#data-model) · [API](#api-guide) · [Setup](#local-setup) · [Testing](#testing) · [Team](#team)

## Showcase

The screenshots show the React application at 1440 × 960 with synthetic accounts and local API fixtures. The assistant conversation is a sample. Select an image to inspect it at full size.

![Customer home with a Dhaka search location, radius control, service categories and nearby providers](docs/assets/readme/customer-home.webp)

| Member sign-in | Local discovery |
| --- | --- |
| ![Sign-in form with customer and provider tabs](docs/assets/readme/member-login.webp) | ![Provider results with rating, distance and per-slot prices](docs/assets/readme/provider-search.webp) |
| Switch between customer and provider access. | Compare providers within the selected radius. |
| **Assisted search** | **Provider profile** |
| ![An assistant conversation recommends a ceiling fan installation service](docs/assets/readme/assistant-recommendation.webp) | ![A verified electrician's profile with two services selected](docs/assets/readme/provider-profile.webp) |
| Describe a job and open a matching listing. | Combine work from one provider into a single visit. |
| **Customer appointment** | **Provider schedule** |
| ![Two selected periods alongside occupied and unavailable slots](docs/assets/readme/booking-slots.webp) | ![Daily schedule with a reserved slot and availability controls](docs/assets/readme/daily-schedule.webp) |
| Select time slots shared by every service. | See reservations and block or reopen free time. |
| **Provider verification** | **Admin dispute queue** |
| ![Eligibility checklist and empty document upload form](docs/assets/readme/verification-application.webp) | ![Administrative dispute counts, status filter and review links](docs/assets/readme/dispute-queue.webp) |
| Check eligibility before submitting documents. | Separate cases awaiting a reply from those ready for review. |

## Feature map

Each module contains four features. Authentication, storage and role checks support all four modules.

| Module | Feature | Implementation |
| --- | --- | --- |
| **1 · Discovery and booking** | 1.1 Service catalog and portfolios | Providers maintain descriptions, prices, inclusions and exclusions. Portfolio images live in Supabase Storage. |
| | 1.2 Booking and estimates | Customers select distinct services from one provider, attach problem images and review a signed server quote. |
| | 1.3 Requests and cancellations | Providers accept or decline. The API checks ownership, status and notice before cancellation and records reasons in history. |
| | 1.4 Marketplace search | Search by provider or service, filter by category, price and rating, then inspect a public profile. |
| **2 · Intelligent discovery and scheduling** | 2.1 Calendar and notifications | Booking changes drive member notifications and Google Calendar updates for connected accounts. Members can retry sync for one booking or in bulk. |
| | 2.2 AI-assisted search | Gemini interprets a problem and can ask follow-up questions. The backend matches the request to catalog listings and saves recommendations with the conversation. |
| | 2.3 Location and ranking | A shared map picker supports address search, reverse geocoding, a movable pin and device location. A temporary search origin can override the saved profile. |
| | 2.4 Dynamic availability | Providers block or reopen individual slots. Creation, rescheduling and acceptance recheck reservations under a database lock. |
| **3 · Execution and transactions** | 3.1 Payments and refunds | Stripe Checkout attempts, payment history and refund requests keep the original charge and subsequent decisions traceable. |
| | 3.2 Service progress | An authenticated WebSocket sends changed progress snapshots and heartbeats. Execution records capture start, finish and duration. |
| | 3.3 Booking chat | Booking participants exchange messages and attachments in a dedicated conversation with WebSocket updates. |
| | 3.4 Completion and disputes | A customer receives a code by email. A paid complaint opens a separate review path with private provider evidence and an audited decision. |
| **4 · Quality and analytics** | 4.1 Invoices | A worker renders PDF invoices from confirmed financial records and queues email delivery and resends. |
| | 4.2 Provider earnings | Providers inspect gross income, commission, refund deductions and net earnings by date, job or category and export CSV. |
| | 4.3 Verification and subscriptions | Admins manually review documents. Approval plus an active paid term enables a verified badge and influences recommended order. |
| | 4.4 Ratings and reviews | Customers rate completed bookings and edit their feedback. Providers can reply. Review aggregates appear in discovery. |

## Engineering decisions

### Two customers choose the same slot

The availability screen is a snapshot. The [booking service](backend/app/services/booking_service.py) takes a provider row lock before the final conflict check, even when no booking exists yet. A competing request for that provider waits. After the first transaction commits, the second checks the latest reservations and manual blocks. A conflict returns HTTP `409` with unavailable slots so the customer can revise the selection.

- **Time.** Four Asia/Dhaka slots start at 09:00, 12:00, 15:00 and 18:00. Each lasts two hours. Customers can book all seven days from today through day 30, until the selected slot starts. Cancellation requires a pending or accepted job and at least 120 minutes' notice.
- **Price.** The [pricing function](backend/app/services/booking_pricing_service.py) multiplies the sum of agreed per-slot prices by the number of slots. The platform fee is 5% of one slot's sum and tax is 10% of the multiplied subtotal. Two services priced at BDT 100 and 200 over two slots cost **BDT 675** including fees and tax.
- **Retries.** A signed quote binds the selected services, prices and slot count. The server checks availability again at submission. A customer-scoped `Idempotency-Key` lets an identical retry recover the original booking when the response is lost.

### Booking lifecycle

```mermaid
flowchart TD
  P[pending] --> A[accepted]
  P --> D[declined]
  P --> X[cancelled]
  A --> X
  A -->|Reschedule| P
  A --> T[on_the_way] --> W[in_progress] --> O[awaiting_otp]
  O -->|Verified code| C[completed]
  O -->|Admin settlement| C
```

Payment has its own status history. An ordinary booking reaches `completed` **before** checkout. In the dispute path, the booking stays at `awaiting_otp` while payment and review proceed. Historical rework decisions can still return a job to `in_progress`. New decisions use the three financial outcomes below.

### When a complaint and a completion code race

The [OTP service](backend/app/services/otp_service.py) generates six digits with Python's `secrets` and stores an HMAC-SHA256 digest bound to the booking, purpose and OTP record. Codes expire after three minutes. Resends have a 30-second cooldown. The resend count resets after a five-minute gap between issues. The fifth counted resend or fifth wrong attempt triggers a five-minute block. Replacing a code preserves wrong attempts until the block clears.

1. A draft complaint leaves verification available. Starting [dispute checkout](backend/app/services/checkout_service.py) locks the booking, reserves the payment attempt and invalidates the code. If verification wins the lock first, it consumes the code, expires drafts and records completion in one transaction.
2. A confirmed unpaid closure allows a fresh code subject to existing limits. The worker checks abandoned attempts. An uncertain creation with no session ID after 23 hours 59 minutes requires reconciliation. OTP stays paused until the payment outcome is known.
3. Confirmed payment creates the formal dispute. The provider has 48 hours to reply. The provider's statement and image are visible only to the provider and administrators. Review can start after a response or the deadline.
4. An admin records a reason and chooses no refund, a partial refund capped at the provider's original net, or a full refund. Refund cases wait for matching Stripe success. [Settlement](backend/app/services/settlement_service.py) links completion history, the admin decision, provider earnings, deductions and the invoice in one transaction.

### Payment retries and accounting

Stripe requests reuse a saved attempt ID across uncertain retries. The [webhook handler](backend/app/services/stripe_webhook_service.py) verifies signatures and matches the session, currency, amount and transaction. It records the unique event ID in the same transaction as the payment changes. A browser redirect alone cannot authorize a complaint or release earnings.

Amounts are stored in integer poisha. Provider net is service revenue less commission and refund deductions. A full refund removes the provider's net earnings. A partial refund deducts the approved amount. Invoice rendering and Brevo delivery run after the financial writes, so an email timeout does not reverse a settlement.

### Identity and trust

- **Session boundary.** Argon2 password checks run off the event loop. The API checks signed JWT access tokens against database sessions. Refresh tokens are hashed in storage and rotated under a row lock. The [browser session store](frontend/src/services/sessionStore.js) uses Web Locks and storage events to keep one active identity across tabs in the same browser profile and origin.
- **Authorization.** Customer, provider and admin routes have distinct access checks. The server also checks booking ownership or participation. Admin login and refresh use separate routes. Google OAuth authorizes Calendar access only.
- **Verification.** A profile with a name, email, phone, address, bio and photo, five qualifying completed and paid jobs, and a rating of at least 4.0 permit an application. An admin reviews the identity image and certificate manually. Approval and a BDT 200 subscription enable the badge for 30 days. Renewal is manual and extends an unexpired term. Fully refunded jobs do not count toward the job threshold. Their reviews can still affect the average.
- **Discovery.** Signup and marketplace searches validate coordinates against a Bangladesh boundary polygon. [Marketplace SQL](backend/app/services/marketplace_service.py) filters by Haversine distance before pagination. Recommended order prioritizes verified providers, higher ratings, shorter distances and then more completed jobs. Explicit nearest and price sorts use their own order.

## Architecture

```mermaid
flowchart TB
  Users["Customer · Provider · Admin"] --> UI
  subgraph Vercel
    UI["React portals"]
  end
  UI -->|Map tiles| OSM["OpenStreetMap"]
  UI <-->|HTTPS and WebSockets| Routes
  subgraph Render
    Routes["FastAPI routes · Pydantic · auth dependencies"] --> Ctrl[Controllers]
    Ctrl --> S[Domain services]
    Worker["Background worker"] --> Jobs["PDF · email · checkout recovery"]
  end
  S -->|Bound SQL| DB[("Neon PostgreSQL")]
  Jobs --> DB
  S --> Files["Supabase Storage"]
  S --> Pay["Stripe Sandbox"]
  Pay -->|Signed webhooks| Routes
  Jobs --> Pay
  Jobs --> Mail[Brevo]
  S --> Mail
  S --> G["Google Calendar"]
  S --> AI[Gemini]
  S --> Geo[Geoapify]
```

**Frontend.** [AppRoutes](frontend/src/routes/AppRoutes.jsx) lazy-loads pages. `AuthProvider` verifies the stored identity before protected routes render. Members share a dashboard layout under `/customer/*` and `/provider/*`. The admin portal has its own layout and guard under `/admin/*`. Hooks own loading and cancellation. Service modules build API requests. Page CSS uses shared colors from [colors.css](frontend/src/styles/colors.css).

**Backend.** The [router registry](backend/app/routes/__init__.py) mounts resource endpoints. FastAPI resolves dependencies and Pydantic models before invoking the handler. Thin controllers coordinate calls. Services perform ownership checks, acquire locks, run parameterized SQL and return data for response serialization. The [application lifespan](backend/app/main.py) starts the [queue worker](backend/app/invoice_pdf_worker.py) and signals it to stop on shutdown.

```text
frontend/
  src/
    routes/  layouts/  context/    Portal routing, shells and authentication
    pages/  components/  hooks/   Screens, shared controls and request state
    services/  utils/  styles/    HTTP clients, helpers and design tokens
  tests/                          Node test suites
backend/
  app/
    routes/  schemas/  core/      Contracts, dependencies and shared policies
    controllers/  services/       Coordination, transactions and integrations
    workers/                      Dispute notification and recovery jobs
  invoice_pdf/                    Node PDF renderer and dependencies
  scripts/  tests/                Admin provisioning and automated tests
database/migrations/              Ordered PostgreSQL schema changes
docs/                             Lifecycle notes and README assets
```

### Technology choices

| Area | Tools and purpose |
| --- | --- |
| Browser | React 19, React Router and Vite for the portals. Recharts for earnings. Leaflet and React Leaflet for maps with OpenStreetMap tiles. |
| API and security | Python, FastAPI, Uvicorn, Pydantic, PyJWT and pwdlib. HTTPX for external requests. WebSockets for chat and progress. |
| Persistence | PostgreSQL on Neon, SQLAlchemy async sessions and asyncpg. Supabase Storage separates public portfolio assets from private uploads. |
| Discovery and scheduling | Geoapify for forward and reverse geocoding, Gemini for problem interpretation and Google Calendar for appointment sync. |
| Financial records | Stripe Sandbox for checkout and refunds, Node.js with PDFKit for invoices and Brevo for transactional email. |
| Delivery and checks | Git and GitHub for collaboration, Vercel and Render for hosting, Python unittest, Node's test runner and Oxlint for local checks. |

## Data model

The diagram follows one booking through the main foreign keys. Optional relationships reflect records that appear later in the job.

```mermaid
erDiagram
    CUSTOMERS ||--o{ BOOKINGS : requests
    PROVIDERS ||--o{ BOOKINGS : receives
    PROVIDERS ||--o{ SERVICES : offers
    BOOKINGS ||--|{ BOOKING_ITEMS : contains
    SERVICES ||--o{ BOOKING_ITEMS : supplies
    BOOKINGS ||--o| PAYMENTS : bills
    PAYMENTS ||--o{ TRANSACTIONS : tracks
    PAYMENTS ||--o{ REFUND_REQUESTS : funds
    BOOKINGS ||--o{ BOOKING_DISPUTES : concerns
```

- UUIDs identify accounts, services and bookings. Session ownership links each login to its role. Booking items retain the agreed price even if the catalog changes.
- `appointment_date` and a checked `slot_numbers` array represent a multi-slot visit. Availability queries test array overlap. `provider_slot_blocks` has a composite provider/date/slot key. Schedule revisions and status changes preserve separate histories.
- A booking can have multiple OTP attempts but only one verified completion code. Each booking can have one conversation and one review. Messages, attachments and review replies reference their parent records. Provider verification applications and paid terms have separate histories.
- Partial unique indexes constrain active payment attempts and OTP records. The [confirmed booking finances view](database/migrations/017_dispute_settlement.sql) checks payment evidence against OTP or settlement history before downstream financial records are created.

## API guide

[Public Swagger UI](https://trackodex.onrender.com/docs) · [Local Swagger UI](http://127.0.0.1:5000/docs) · [Local OpenAPI schema](http://127.0.0.1:5000/openapi.json)

Protected HTTP routes expect `Authorization: Bearer <access-token>`. The server derives the actor from the session. Marketplace reads use query filters and `limit` / `offset`. Booking queues use `status`, `page` and `limit`.

| Domain | Representative request | Contract |
| --- | --- | --- |
| Identity | `POST /api/auth/customer/login` · `GET /api/auth/me` | Issue member tokens and verify the current session. |
| Location | `POST /api/location/search` · `POST /api/location/reverse` | Proxy address and coordinate lookups through the backend. |
| Discovery | `GET /api/marketplace/providers` | Supply latitude, longitude and search radius. |
| Assistant | `POST /api/assistant/sessions/{session_id}/messages` | Submit a problem and search origin in a customer session. |
| Booking | `POST /api/bookings/quote` · `POST /api/bookings` | Review the price, then submit with an idempotency key. |
| Availability | `GET /api/providers/{provider_id}/availability` · `PUT /api/booking-requests/schedule/slots` | Read a date or change one slot as its provider. |
| Live updates | `WS /api/chat/ws/{conversation_id}` · `WS /api/booking-requests/{booking_id}/progress/stream` | Authenticate the connection and check participation. |
| Completion | `POST /api/booking-requests/{booking_id}/completion/verify` | Assigned provider submits a six-digit string. |
| Administration | `PATCH /api/admin/disputes/{dispute_id}/resolve` · `GET /api/admin/verifications` | Apply a reviewed decision or inspect the verification queue. |
| Finance | `GET /api/invoices` · `GET /api/provider/earnings/summary` | Read customer invoices or the signed-in provider's earnings. |

Validation failures generally return `422`. Recheck session and role on `401` or `403`. A `409` can mean the booking changed while a form was open. OTP cooldowns return `429` with `Retry-After`.

## Local setup

Use Git, Python 3.14, Node.js 24 with npm, PostgreSQL 16 with `psql`, and a browser with Web Locks support. Use an isolated database and development integrations. The commands below start in the repository root after cloning.

```sh
git clone https://github.com/mosheeurrahman/Trackodex.git KaajShongi
cd KaajShongi
```

### 1. Install dependencies

**Windows PowerShell**

```powershell
py -3.14 -m venv backend/.venv
.\backend\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
npm.cmd ci --prefix backend/invoice_pdf
npm.cmd ci --prefix frontend
Copy-Item backend/.env.example backend/.env
Copy-Item frontend/.env.example frontend/.env
```

**Linux or macOS**

```sh
python3.14 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements.txt
npm ci --prefix backend/invoice_pdf
npm ci --prefix frontend
cp backend/.env.example backend/.env
cp frontend/.env.example frontend/.env
```

### 2. Configure the environment

Edit the local copies of the [backend template](backend/.env.example) and [frontend template](frontend/.env.example). Keep all secrets on the backend. Vite embeds browser variables in the client bundle.

| Scope | Variables | Purpose |
| --- | --- | --- |
| Frontend | `VITE_API_URL` | API origin, normally `http://localhost:5000` locally. |
| Backend · required | `DATABASE_URL`, `JWT_SECRET_KEY` | Use a `postgresql+asyncpg://` SQLAlchemy URL for the isolated database and a fresh signing secret. |
| Backend · required | `SUPABASE_URL`, `SUPABASE_SECRET_KEY`, `GEOAPIFY_API_KEY` | Storage client and geocoding. These settings are required by the configuration model. |
| Backend · defaults | `ENVIRONMENT`, `FRONTEND_URL`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `REFRESH_TOKEN_EXPIRE_DAYS` | Environment, allowed browser origins and session lifetimes. Match the browser origin exactly, including port. |
| Admin provisioning | `ADMIN_NAME`, `ADMIN_EMAIL`, `ADMIN_PASSWORD` | Only needed to create the initial local administrator. |
| AI and Calendar | `GEMINI_API_KEY`, `GEMINI_MODEL`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI` | Enable the corresponding feature. Register the Calendar callback at `http://localhost:5000/api/calendar/google/callback` for local use. |
| Completion and mail | `OTP_HASH_SECRET`, `BREVO_API_KEY`, `BREVO_SENDER_EMAIL`, `BREVO_SENDER_NAME` | Use a separate OTP secret and a verified Brevo sender for completion and delivery. |
| Test payments | `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `PROVIDER_COMMISSION_BPS` | Sandbox credentials and commission in basis points. Forward test events to `/api/payments/stripe/webhook`. |

Use a public `portfolio_image` bucket for public profile and portfolio images. Keep `problem_image` and `provider-verification` **private**. Use only synthetic documents in development.

### 3. Initialize a fresh database

With PostgreSQL running locally, use a local role allowed to create databases. Check the active PostgreSQL host first. These commands assume local `createdb` and `psql` defaults. **Never replay this sequence against a shared or populated database.** Run each file once in filename order, including both `008` files. Stop on the first error.

```powershell
# Windows PowerShell
createdb kaaj_local
if ($LASTEXITCODE -ne 0) { throw "Database creation failed" }
Get-ChildItem database/migrations/*.sql | Sort-Object Name | ForEach-Object {
    psql -X -v ON_ERROR_STOP=1 -d kaaj_local -f $_.FullName
    if ($LASTEXITCODE -ne 0) { throw "Migration failed at $($_.Name)" }
}
```

```sh
# Linux or macOS
(
  set -e
  createdb kaaj_local
  for file in database/migrations/*.sql; do
    psql -X -v ON_ERROR_STOP=1 -d kaaj_local -f "$file"
  done
)
```

Point `DATABASE_URL` at this same database. The migrations create the schema without a demo catalog. To try a listing, add a category in the new local database, then register a provider and publish a service.

```sql
INSERT INTO categories (name) VALUES ('Electrical') ON CONFLICT (name) DO NOTHING;
```

### 4. Start the application

In one terminal, change to `backend`. Run the command for your platform. For optional admin access, use the same virtual environment to run `python -m scripts.provision_admin` from this directory after configuring the admin fields.

```powershell
# Windows PowerShell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 5000
```

```sh
# Linux or macOS
cd backend
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 5000
```

In a second terminal run `cd frontend` and `npm run dev` (PowerShell can use `npm.cmd run dev`). Open [localhost:5173](http://localhost:5173) and [API docs on port 5000](http://localhost:5000/docs). Use separate browser profiles to test both sides of a booking simultaneously.

## Deployment

Vercel serves the Vite build. [SPA rewrites](frontend/vercel.json) send direct portal links to `index.html`. Render runs FastAPI with the Python requirements and Node invoice dependencies installed. The API connects to Neon and Supabase Storage. Set `VITE_API_URL` to the HTTPS API origin at build time and include the Vercel origin in `FRONTEND_URL`.

The queue worker shares the API process. While that process is stopped, PDF rendering, email delivery and checkout recovery wait. The public demo depends on configured third-party services and sandbox credentials.

## Testing

| Working directory | Command | Scope |
| --- | --- | --- |
| `backend/` with the virtual environment active | `python -B -m unittest discover -s tests -v` | Service logic, ASGI requests, mocked integrations and opt-in database cases. |
| `frontend/` | `node --test` | Booking lifecycle, slot selection and earnings utilities. |
| `frontend/` | `npm run lint` · `npm run build` | Oxlint and the Vite production bundle. |

The [slot tests](backend/tests/test_provider_slots.py) race booking writes against provider blocks. The [settlement suite](backend/tests/test_settlement.py) exercises competing completion paths, delayed events and refund recovery. Mocked external calls cannot establish live delivery or payment behavior.

Database suites write fixtures. Use a separately migrated disposable `kaaj_test` database with an asyncpg connection over a Unix socket under `/tmp/` for `SETTLEMENT_TEST_DATABASE_URL`. Set `EARNINGS_TEST_DATABASE_URL` for earnings coverage. Without these settings, database-dependent tests can be skipped. See the [lifecycle and worker notes](docs/service-lifecycle.md) for additional context and the [ordered migrations](database/migrations) for the current schema.

## Team

| Contributor | Project role | GitHub |
| --- | --- | --- |
| [Moshe-Ur Rahman](https://www.linkedin.com/in/mosheeurrahman/) | **Team Lead** | [@mosheeurrahman](https://github.com/mosheeurrahman) |
| [Tanvir Hasan](https://www.linkedin.com/in/tanvir-hasan-92a73421b/) | Team member | [@Tanvir8th](https://github.com/Tanvir8th) |
| [Muhtasim Fuad](https://www.linkedin.com/in/real-muhtasim-fuad/) | Team member | [@mfd-7](https://github.com/mfd-7) |
| [Pushpita Rahman](https://www.linkedin.com/in/pushpita-rahman-48b459294/) | Team member | [@Pushpitaaaa](https://github.com/Pushpitaaaa) |

Moshe-Ur Rahman led the team and implemented booking requests and cancellations, conflict-free scheduling, OTP completion and disputes, and provider verification and subscriptions.

---

## Feature 4.4 Code Walkthrough (`recommended` — Full 7-Layer Steps)

### 1. Page (`frontend/src/pages/reviews/ReviewsPage.jsx`)
```jsx
// emptyDraft (line 64)
const emptyDraft = { rating: 5, comment: "", recommended: false };

// PendingReviews form (above line 167: -- review button: New review form actions)
<label className="rev-field__label">
  <input
    type="checkbox"
    checked={Boolean(draft.recommended)}
    onChange={(e) => updateDraft(booking.booking_id, { recommended: e.target.checked })}
    disabled={isSaving}
  />{" "}
  Would recommend
</label>

// Inside handleSubmitReview
const { rating, comment, recommended } = drafts[bookingId] || emptyDraft;
await submitBookingReview(bookingId, rating, trimmed, Boolean(recommended));

// Edit state (below line 203: -- review: Inline edit state)
const [editRecommended, setEditRecommended] = useState(false);

// Inside startEditReview(review)
setEditRecommended(Boolean(review.recommended));

// Inside handleSaveReviewEdit
await updateCustomerReview(reviewId, editRating, trimmed, editRecommended);

// Checkbox inside inline edit form (below textarea)
<label className="rev-field__label">
  <input
    type="checkbox"
    checked={editRecommended}
    onChange={(e) => setEditRecommended(e.target.checked)}
  />{" "}
  Would recommend
</label>

// Display on review card (next to review.comment; hide when null)
{review.recommended !== null && review.recommended !== undefined && (
  <span className="rev-status-badge">
    Recommended: {review.recommended ? "Yes" : "No"}
  </span>
)}
```

### 2. Service JS (`frontend/src/services/reviewService.js`)
```js
export function submitBookingReview(bookingId, rating, comment, recommended) {
  return postJson(
    "/api/reviews",
    { booking_id: bookingId, rating, comment, recommended },
    { authenticated: true }
  );
}

export function updateCustomerReview(reviewId, rating, comment, recommended) {
  return patchJson(
    `/api/reviews/${encodeURIComponent(reviewId)}`,
    { rating, comment, recommended },
    { authenticated: true }
  );
}
```

### 3. Routes (`backend/app/routes/review_routes.py`)
```python
# In submit_review (POST /api/reviews)
return await controller.create_review(
    data.booking_id, data.rating, data.comment, data.recommended, current_user, db
)

# In edit_review (PATCH /api/reviews/{review_id})
return await controller.update_review(
    review_id, data.rating, data.comment, data.recommended, current_user, db
)
```

### 4. Controller (`backend/app/controllers/review_controller.py`)
```python
async def create_review(
    booking_id: UUID, rating: int, comment: str, recommended: bool, current_user: dict, db: AsyncSession
) -> dict:
    return await review_service.create_review(
        booking_id, rating, comment, recommended, current_user, db
    )

async def update_review(
    review_id: UUID, rating: int, comment: str, recommended: bool, current_user: dict, db: AsyncSession
) -> dict:
    return await review_service.update_review(
        review_id, rating, comment, recommended, current_user, db
    )
```

### 5. Backend Service (`backend/app/services/review_service.py`)
```python
# 5a. _fetch_review_rows: add r.recommended to SELECT and GROUP BY
SELECT
    r.review_id, r.booking_id, r.customer_id, r.provider_id,
    r.rating, r.comment, r.recommended, r.created_at, r.updated_at, ...
GROUP BY
    r.review_id, r.booking_id, r.customer_id, r.provider_id,
    r.rating, r.comment, r.recommended, r.created_at, r.updated_at, ...

# 5b. _format_review: include recommended in returned dict
"recommended": row["recommended"],

# 5c. create_review: accept recommended: bool and save in INSERT
INSERT INTO reviews (booking_id, customer_id, provider_id, rating, comment, recommended, created_at, updated_at)
VALUES (:booking_id, :customer_id, :provider_id, :rating, :comment, :recommended, :now, :now)

# 5d. update_review: accept recommended: bool and save in UPDATE
UPDATE reviews
SET rating = :rating, comment = :comment, recommended = :recommended, updated_at = :now
WHERE review_id = :review_id
```

### 6. Database Migration (`database/migrations/020_review_recommended.sql`)
```sql
ALTER TABLE reviews ADD COLUMN recommended BOOLEAN;
```

### 7. Schema (`backend/app/schemas/review_schema.py`)
```python
class CreateReviewRequest(BaseModel):
    booking_id: UUID
    rating: int = Field(ge=1, le=5)
    comment: str = Field(min_length=1, max_length=2000)
    recommended: bool = False

class UpdateReviewRequest(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: str = Field(min_length=1, max_length=2000)
    recommended: bool = False

class ReviewItem(BaseModel):
    # ... existing fields ...
    recommended: bool | None = None
```

