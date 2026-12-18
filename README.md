# KaajShongi

KaajShongi is an AI-powered local service booking and management platform that connects customers with service providers such as electricians, plumbers, AC repair technicians, tutors, and home cleaning professionals.

The platform manages the entire service lifecycle, from finding a service and booking an appointment to payment, service completion, and customer feedback.

## Live Website

https://kaajshongi.vercel.app/

## Core Features

### Module 1 — Service Discovery & Booking Management
- Service catalog and portfolio management
- Service booking and automatic cost estimation
- Booking request and cancellation management
- Service search and marketplace discovery

### Module 2 — Intelligent Discovery & Scheduling
- Google Calendar synchronization and appointment notifications
- AI-powered problem diagnosis and service recommendations
- Location-based provider discovery and ranking
- Dynamic availability and conflict-free scheduling

### Module 3 — Service Execution & Transactions
- Stripe-based test payments and refund management
- Real-time service lifecycle tracking
- Real-time customer-provider communication
- OTP-based service completion and dispute management

### Module 4 — Quality Assurance & Business Analytics
- Automated PDF invoice generation and email delivery
- Provider earnings and financial analytics
- Provider verification and subscription management
- Ratings, reviews, recommendations, and skill endorsements

## User Roles

- **Customer:** Browse services, book appointments, make payments,
  communicate with providers, and review completed services.
- **Service Provider:** Manage services, portfolios, bookings,
  schedules, service progress, and earnings.
- **Administrator:** Manage platform activities, review disputes,
  and handle provider verification.

## Technology Stack

| Component | Technology |
|---|---|
| Frontend | React.js, Vite, JavaScript |
| Backend | Python, FastAPI |
| ASGI Server | Uvicorn |
| Database | PostgreSQL (Neon) |
| Database Access | SQLAlchemy, Raw SQL |
| File Storage | Supabase Storage |
| Authentication | JWT, Access & Refresh Tokens |
| Real-Time Communication | WebSocket |
| Interactive Maps | Leaflet.js |
| Version Control | Git, GitHub |
| Frontend Deployment | Vercel |
| Backend Deployment | Render |

## External API Integrations

- **Google Gemini API** — AI assistant and service recommendations
- **Google Calendar API** — Appointment synchronization
- **Google OAuth** — Google account authorization
- **Geoapify API** — Location search and geocoding
- **Stripe Sandbox** — Test payments and refunds
- **Brevo API** — Email OTP verification and invoice delivery

## Project Structure

    KaajShongi/
    ├── frontend/       # React application
    ├── backend/        # FastAPI application
    ├── database/       # PostgreSQL migrations
    └── README.md

## Development Architecture

- REST API-based frontend and backend communication
- Route, Controller, and Service architecture
- Role-based access control and resource ownership validation
- Database versioning through SQL migration files
- Reusable React components and centralized color management
- Separate customer, provider, and administrator interfaces

## Team

KaajShongi is a university software development project developed
by a team of four members using a module-based development approach.

The listed features represent the overall project scope.
All payment transactions use Stripe's testing environment,
and no real money is transferred.