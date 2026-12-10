import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "../hooks/useAuth.js";
import DashboardLayout from "../layouts/DashboardLayout.jsx";
import LoginPage from "../pages/auth/LoginPage.jsx";
import SignupPage from "../pages/auth/SignupPage.jsx";
import DashboardPage from "../pages/dashboard/DashboardPage.jsx";
import ProtectedRoute from "./ProtectedRoute.jsx";
import PublicRoute from "./PublicRoute.jsx";
import ServiceDetailsPage from "../pages/services/ServiceDetailsPage.jsx";
import BookingPage from "../pages/bookings/BookingPage.jsx";
import CustomerBookingsPage from "../pages/bookings/CustomerBookingsPage.jsx";
import BookingDetailsPage from "../pages/bookings/BookingDetailsPage.jsx";
function HomeRedirect() {
  const { status } = useAuth();
  if (status === "initializing") return null;
  return <Navigate to={status === "authenticated" ? "/dashboard" : "/login"} replace />;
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
       <Route element={<DashboardLayout title="Dashboard" />}>
         <Route path="/dashboard" element={<DashboardPage />} />
         <Route path="/services/:serviceId" element={<ServiceDetailsPage />} />
         <Route path="/services/:serviceId/book" element={<BookingPage />} />
         <Route path="/my-bookings" element={<CustomerBookingsPage />} />
         <Route path="/my-bookings/:bookingId" element={<BookingDetailsPage />}/>
       </Route>
      </Route>
    </Routes>
  );
}
