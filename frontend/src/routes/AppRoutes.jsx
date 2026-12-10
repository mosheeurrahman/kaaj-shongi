import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "../hooks/useAuth.js";
import DashboardLayout from "../layouts/DashboardLayout.jsx";
import NotFoundPage from "../pages/NotFoundPage.jsx";
import LoginPage from "../pages/auth/LoginPage.jsx";
import SignupPage from "../pages/auth/SignupPage.jsx";
import BookingDetailsPage from "../pages/bookings/BookingDetailsPage.jsx";
import BookingPage from "../pages/bookings/BookingPage.jsx";
import CustomerBookingsPage from "../pages/bookings/CustomerBookingsPage.jsx";
import ProviderBookingsPage from "../pages/bookings/ProviderBookingsPage.jsx";
import ProviderDashboardPage from "../pages/dashboard/ProviderDashboardPage.jsx";
import ClientHomePage from "../pages/home/ClientHomePage.jsx";
import ProviderProfilePage from "../pages/profile/ProviderProfilePage.jsx";
import CreateServicePage from "../pages/services/CreateServicePage.jsx";
import EditServicePage from "../pages/services/EditServicePage.jsx";
import MyServicesPage from "../pages/services/MyServicesPage.jsx";
import ServiceDetailsPage from "../pages/services/ServiceDetailsPage.jsx";
import ProtectedRoute from "./ProtectedRoute.jsx";
import PublicRoute from "./PublicRoute.jsx";
import RoleRoute from "./RoleRoute.jsx";
import { getLandingPath, landingPaths } from "./landingPath.js";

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
      <Route element={<PublicRoute />}>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/signup" element={<SignupPage />} />
      </Route>
      <Route element={<ProtectedRoute />}>
        <Route element={<RoleRoute />}>
          <Route element={<DashboardLayout title="Dashboard" />}>
            <Route path={landingPaths.customer} element={<ClientHomePage />} />
            <Route path={landingPaths.provider} element={<ProviderDashboardPage />} />
            <Route path="/provider/services" element={<MyServicesPage />} />
            <Route path="/provider/services/:serviceId/edit" element={<EditServicePage />} />
            <Route path="/services/create" element={<CreateServicePage />} />
            <Route path="/services/:serviceId" element={<ServiceDetailsPage />} />
            <Route path="/services/:serviceId/book" element={<BookingPage />} />
            <Route path="/my-bookings" element={<CustomerBookingsPage />} />
            <Route path="/my-bookings/:bookingId" element={<BookingDetailsPage />} />
            <Route path="/provider/profile" element={<ProviderProfilePage />} />
            <Route path="/provider/bookings" element={<ProviderBookingsPage />} />
          </Route>
        </Route>
      </Route>
    </Routes>
  );
}
