import { lazy, Suspense } from "react";
import { Navigate, Outlet, Route, Routes, useLocation } from "react-router-dom";
import Footer from "../components/common/Footer.jsx";
import { useAuth } from "../hooks/useAuth.js";
import DashboardLayout from "../layouts/DashboardLayout.jsx";
import NotFoundPage from "../pages/NotFoundPage.jsx";
import LoginPage from "../pages/auth/LoginPage.jsx";
import SignupPage from "../pages/auth/SignupPage.jsx";
import ProtectedRoute from "./ProtectedRoute.jsx";
import PublicRoute from "./PublicRoute.jsx";
import RoleRoute from "./RoleRoute.jsx";
import { assistantPath } from "./assistantPath.js";
import { bookingPaths, customerBookingInvoiceRoute } from "./bookingPaths.js";
import { earningsPath } from "./earningsPath.js";
import { getLandingPath, landingPaths } from "./landingPath.js";
import { transactionPaths } from "./transactionPaths.js";

const AboutPage = lazy(() => import("../pages/about/AboutPage.jsx"));
const CustomerAssistantPage = lazy(() => import("../pages/assistant/CustomerAssistantPage.jsx"));
const CustomerBookingDetailsPage = lazy(() => import("../pages/bookings/CustomerBookingDetailsPage.jsx"));
const CreateBookingPage = lazy(() => import("../pages/bookings/CreateBookingPage.jsx"));
const CustomerBookingsPage = lazy(() => import("../pages/bookings/CustomerBookingsPage.jsx"));
const ProviderBookingDetailsPage = lazy(() => import("../pages/bookings/ProviderBookingDetailsPage.jsx"));
const ProviderBookingsPage = lazy(() => import("../pages/bookings/ProviderBookingsPage.jsx"));
const ProviderDashboardPage = lazy(() => import("../pages/dashboard/ProviderDashboardPage.jsx"));
const CustomerHomePage = lazy(() => import("../pages/home/CustomerHomePage.jsx"));
const CustomerInvoiceDetailsPage = lazy(() => import("../pages/invoices/CustomerInvoiceDetailsPage.jsx"));
const ProviderVerificationPage = lazy(() => import("../pages/verification/ProviderVerificationPage.jsx"));
const MemberProfilePage = lazy(() => import("../pages/profile/ProviderProfilePage.jsx"));
const PublicProviderProfilePage = lazy(() => import("../pages/profile/PublicProviderProfilePage.jsx"));
const MarketplaceSearchPage = lazy(() => import("../pages/search/MarketplaceSearchPage.jsx"));
const CalendarPage = lazy(() => import("../pages/calendar/CalendarPage.jsx"));
const MessagesPage = lazy(() => import("../pages/chat/MessagesPage.jsx"));
const ReviewsPage = lazy(() => import("../pages/reviews/ReviewsPage.jsx"));
const ProviderCreateServicePage = lazy(() => import("../pages/services/ProviderCreateServicePage.jsx"));
const ProviderEditServicePage = lazy(() => import("../pages/services/ProviderEditServicePage.jsx"));
const ProviderServicesPage = lazy(() => import("../pages/services/ProviderServicesPage.jsx"));
const ServiceDetailsPage = lazy(() => import("../pages/services/ServiceDetailsPage.jsx"));
const TransactionsPage = lazy(() => import("../pages/payments/TransactionsPage.jsx"));
const AdminRoutes = lazy(() => import("./AdminRoutes.jsx"));
const ProviderEarningsPage = lazy(() => import("../pages/earnings/ProviderEarningsPage.jsx"));
const ProviderEarningDetailsPage = lazy(() => import("../pages/earnings/ProviderEarningDetailsPage.jsx"));

function HomeRedirect() {
  const { status, account } = useAuth();
  if (status === "initializing") return null;
  if (status !== "authenticated") return <Navigate to="/login" replace />;

  const destination = getLandingPath(account?.role);
  return destination ? <Navigate to={destination} replace /> : <NotFoundPage />;
}

const memberPages = [
  [landingPaths.customer, "Home", CustomerHomePage],
  [assistantPath, "AI Assistant", CustomerAssistantPage],
  ["/customer/search", "Search", MarketplaceSearchPage],
  ["/customer/providers/:providerId", "Provider Profile", PublicProviderProfilePage],
  ["/customer/services/:serviceId/book", "Book Service", CreateBookingPage],
  [customerBookingInvoiceRoute, "Invoice", CustomerInvoiceDetailsPage],
  [landingPaths.provider, "Dashboard", ProviderDashboardPage],
  ["/provider/profile", "My Profile", MemberProfilePage],
  ["/customer/profile", "My Profile", MemberProfilePage],
  ["/customer/profile/edit", "Edit Profile", MemberProfilePage],
  ["/provider/verification", "Verification", ProviderVerificationPage],
  ["/provider/services", "My Services", ProviderServicesPage],
  ["/provider/services/create", "Create Service", ProviderCreateServicePage],
  ["/provider/services/:serviceId/edit", "Edit Service", ProviderEditServicePage],
  [earningsPath, "Earnings", ProviderEarningsPage],
  [`${earningsPath}/jobs/:bookingId`, "Earnings", ProviderEarningDetailsPage],
  [bookingPaths.customer, "My Bookings", CustomerBookingsPage],
  [`${bookingPaths.customer}/:bookingId`, "My Bookings", CustomerBookingDetailsPage],
  [bookingPaths.provider, "Booking Management", ProviderBookingsPage],
  [`${bookingPaths.provider}/:bookingId`, "Booking Management", ProviderBookingDetailsPage],
  ...["customer", "provider"].flatMap((role) => [
    [`/${role}/calendar`, "Calendar", CalendarPage],
    [`/${role}/messages`, "Messages", MessagesPage],
    [`/${role}/reviews`, "Reviews", ReviewsPage],
    [`/${role}/services/:serviceId`, "Service Details", ServiceDetailsPage],
    [transactionPaths[role], "Transactions", TransactionsPage],
  ]),
].map(([path, title, Component]) => ({ path, title, Component }));

const legacyPaths = [
  ["/home", "customer"],
  ["/dashboard", "provider"],
  ["/search", "customer"],
  ["/providers/:providerId", "customer"],
  ["/services/create", "provider"],
  ["/services/:serviceId/book", "customer"],
  ["/services/:serviceId"],
  ["/calendar"],
  ["/messages"],
  ["/reviews"],
];

function LegacyRedirect({ role }) {
  const { account } = useAuth();
  const { pathname, search, hash, state } = useLocation();
  const destination = { pathname: `/${role ?? account.role}${pathname}`, search, hash };
  return <Navigate to={destination} state={state} replace />;
}

export default function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<HomeRedirect />} />
      <Route path="/admin/*" element={<Suspense fallback={<p role="status">Loading admin portal…</p>}><AdminRoutes /></Suspense>} />
      <Route element={<><Outlet /><Footer /></>}>
        <Route path="/about" element={<Suspense fallback={<p role="status">Loading…</p>}><AboutPage /></Suspense>} />
        <Route element={<PublicRoute />}>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/signup" element={<SignupPage />} />
        </Route>
      </Route>
      <Route element={<ProtectedRoute />}>
        {legacyPaths.map(([path, role]) => (
          <Route key={path} path={path} element={<LegacyRedirect role={role} />} />
        ))}
        {Object.keys(landingPaths).map((role) => (
          <Route key={role} path={`/${role}`} element={<RoleRoute role={role} />}>
            <Route index element={<Navigate to={landingPaths[role]} replace />} />
            <Route element={<DashboardLayout pages={memberPages} />}>
              {memberPages.filter(({ path }) => path.startsWith(`/${role}/`)).map(({ path, Component }) => (
                <Route key={path} path={path} element={<Component />} />
              ))}
            </Route>
          </Route>
        ))}
      </Route>
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}
