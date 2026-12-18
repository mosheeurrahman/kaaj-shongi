import { lazy, Suspense } from "react";
import { Navigate, Outlet, Route, Routes } from "react-router-dom";
import { useAuth } from "../hooks/useAuth.js";
import DashboardLayout from "../layouts/DashboardLayout.jsx";
import NotFoundPage from "../pages/NotFoundPage.jsx";
import CustomerAssistantPage from "../pages/assistant/CustomerAssistantPage.jsx";
import LoginPage from "../pages/auth/LoginPage.jsx";
import SignupPage from "../pages/auth/SignupPage.jsx";
import CustomerBookingDetailsPage from "../pages/bookings/CustomerBookingDetailsPage.jsx";
import CreateBookingPage from "../pages/bookings/CreateBookingPage.jsx";
import CustomerBookingsPage from "../pages/bookings/CustomerBookingsPage.jsx";
import ProviderBookingDetailsPage from "../pages/bookings/ProviderBookingDetailsPage.jsx";
import ProviderBookingsPage from "../pages/bookings/ProviderBookingsPage.jsx";
import ProviderDashboardPage from "../pages/dashboard/ProviderDashboardPage.jsx";
import CustomerHomePage from "../pages/home/CustomerHomePage.jsx";
import CustomerInvoiceDetailsPage from "../pages/invoices/CustomerInvoiceDetailsPage.jsx";
import ProviderProfilePage from "../pages/profile/ProviderProfilePage.jsx";
import PublicProviderProfilePage from "../pages/profile/PublicProviderProfilePage.jsx";
import MarketplaceSearchPage from "../pages/search/MarketplaceSearchPage.jsx";
import CalendarPage from "../pages/calendar/CalendarPage.jsx";
import MessagesPage from "../pages/chat/MessagesPage.jsx";
import ReviewsPage from "../pages/reviews/ReviewsPage.jsx";
import ProviderCreateServicePage from "../pages/services/ProviderCreateServicePage.jsx";
import ProviderEditServicePage from "../pages/services/ProviderEditServicePage.jsx";
import ProviderServicesPage from "../pages/services/ProviderServicesPage.jsx";
import ServiceDetailsPage from "../pages/services/ServiceDetailsPage.jsx";
import TransactionsPage from "../pages/payments/TransactionsPage.jsx";
import ProtectedRoute from "./ProtectedRoute.jsx";
import PublicRoute from "./PublicRoute.jsx";
import RoleRoute from "./RoleRoute.jsx";
import { assistantPath } from "./assistantPath.js";
import { bookingPaths, customerBookingInvoiceRoute } from "./bookingPaths.js";
import { earningsPath } from "./earningsPath.js";
import { getLandingPath, landingPaths } from "./landingPath.js";
import { transactionPaths } from "./transactionPaths.js";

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

export default function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<HomeRedirect />} />
      <Route path="/admin/*" element={<Suspense fallback={<p role="status">Loading admin portal…</p>}><AdminRoutes /></Suspense>} />
      <Route element={<PublicRoute />}>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/signup" element={<SignupPage />} />
      </Route>
      <Route element={<ProtectedRoute />}>
        <Route element={<RoleRoute />}>
          <Route element={<DashboardLayout title="Dashboard" />}>
            <Route path={landingPaths.customer} element={<CustomerHomePage />} />
            <Route path={assistantPath} element={<CustomerAssistantPage />} />
            <Route path="/search" element={<MarketplaceSearchPage />} />
            <Route path="/calendar" element={<CalendarPage />} />
            <Route path="/messages" element={<MessagesPage />} />
            <Route path="/reviews" element={<ReviewsPage />} />
            <Route path="/providers/:providerId" element={<PublicProviderProfilePage />} />
            <Route path={landingPaths.provider} element={<ProviderDashboardPage />} />
            <Route path="/provider/services" element={<ProviderServicesPage />} />
            <Route path="/provider/services/:serviceId" element={<ServiceDetailsPage />} />
            <Route path="/provider/services/:serviceId/edit" element={<ProviderEditServicePage />} />
            <Route path="/services/create" element={<ProviderCreateServicePage />} />
            <Route path="/services/:serviceId" element={<ServiceDetailsPage />} />
            <Route path="/services/:serviceId/book" element={<CreateBookingPage />} />
            <Route path={bookingPaths.customer} element={<CustomerBookingsPage />} />
            <Route path={`${bookingPaths.customer}/:bookingId`} element={<CustomerBookingDetailsPage />} />
            <Route path={customerBookingInvoiceRoute} element={<CustomerInvoiceDetailsPage />} />
            <Route path="/provider/profile" element={<ProviderProfilePage />} />
            <Route path={bookingPaths.provider} element={<ProviderBookingsPage />} />
            <Route path={`${bookingPaths.provider}/:bookingId`} element={<ProviderBookingDetailsPage />} />
            <Route path={transactionPaths.customer} element={<TransactionsPage />} />
            <Route path={transactionPaths.provider} element={<TransactionsPage />} />
            <Route element={<Suspense fallback={<p role="status">Loading earnings…</p>}><Outlet /></Suspense>}>
              <Route path={earningsPath} element={<ProviderEarningsPage />} />
              <Route path={`${earningsPath}/jobs/:bookingId`} element={<ProviderEarningDetailsPage />} />
            </Route>
          </Route>
        </Route>
      </Route>
    </Routes>
  );
}
