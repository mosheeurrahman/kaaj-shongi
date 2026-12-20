# KaajShongi frontend

The frontend uses React, Vite, and React Router.

## Local development

From `frontend/`, run `npm run dev` with the project dependencies installed. Set
`VITE_API_URL` in your local `.env` to your development backend. See
`.env.example` for the variable name and example URL.

Run `npm run lint` and `npm run build` before sharing a frontend change.

## Where frontend code belongs

| Location | Responsibility |
| --- | --- |
| `src/pages/` | Route-level screens with their page-specific styles. Login and signup share a stylesheet in `pages/auth/`. |
| `src/components/` | Reusable UI, including the dashboard header and sidebar. |
| `src/layouts/` | Shared page structures. `DashboardLayout` wraps authenticated pages. |
| `src/routes/` | Route definitions and navigation guards. |
| `src/context/` | Shared application state. `AuthProvider` restores the current tab's session and handles sign-in and signup. |
| `src/hooks/` | Reusable React hooks, including `useAuth` for accessing authentication state. |
| `src/services/` | Backend requests. `api.js` configures the API base URL and shared JSON handling. `authService.js` owns authentication requests. |
| `src/styles/` | Global resets and theme variables. |
| `public/` | Static files served by URL, including the auth images and brand assets. |

Use `src/utils/` for general helpers. Use PascalCase for component and page
filenames, with a `Customer` or `Provider` prefix for role-specific UI. Use
descriptive camelCase for shared services, hooks, and helpers.

## Authentication and routing

Visitors start at `/login` and can open `/signup`. Login, signup, and authenticated
visits to the root or an auth page lead customers to `/customer/home` and providers
to `/provider/dashboard`. Admins use `/admin/login` and land on `/admin/dashboard`. All three portals use the shared layout. Opening the other
role's landing page displays Page Not Found at the requested URL. Logout revokes
the backend session before clearing the browser's tokens and returning to
`/login`.

- `src/pages/home/CustomerHomePage.jsx` is the customer Home page.
- `src/pages/dashboard/ProviderDashboardPage.jsx` is the provider workspace.
- `src/pages/profile/ProviderProfilePage.jsx` serves the existing `/provider/profile` route.

### Booking routes

| Role | Page | URL |
| --- | --- | --- |
| Customer | Booking creation (`CreateBookingPage.jsx`) | `/customer/services/:serviceId/book` |
| Customer | My Bookings | `/customer/bookings` |
| Customer | Booking details | `/customer/bookings/:bookingId` |
| Provider | Bookings | `/provider/bookings` |
| Provider | Booking details | `/provider/bookings/:bookingId` |

The booking lists and details require the corresponding role. Signed-out
visitors go to `/login`. Signed-in users with the other role see Page Not Found.
Booking detail URLs use the booking UUID as the route parameter. The booking
pages show names, appointment information, and statuses.

The token pair stays in `sessionStorage`. The access token supplies the account
ID, role, expiry, and customer display name for frontend state. FastAPI verifies sessions and grants
access to protected backend resources. The Vercel rewrites serve the Vite app
when the existing client-side routes are opened directly.
