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

Add `src/utils/` for general helpers as needed. Use PascalCase for component
and page filenames and descriptive camelCase for services and helpers.

## Authentication and routing

Visitors start at `/login` and can open `/signup`. Login and signup lead to
`/dashboard`, which provides the shared dashboard layout with an empty main
area. An authenticated visit to the root or an auth page also leads to the
dashboard. Logout revokes the backend session before clearing the browser's
tokens and returning to `/login`.

The token pair stays in `sessionStorage`. The access token supplies the account
ID, role, and expiry for frontend state. FastAPI verifies sessions and grants
access to protected backend resources. The Vercel rewrites serve the Vite app
when the existing client-side routes are opened directly.
