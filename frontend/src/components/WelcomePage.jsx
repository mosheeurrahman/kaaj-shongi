import { useCallback, useState } from "react";
import AccountAccess from "../auth/AccountAccess.jsx";
import useCategories from "../hooks/useCategories.js";
import usePageNavigation from "../hooks/usePageNavigation.js";
import { pageFor } from "../utils/pages.js";
import BookingPage from "./BookingPage.jsx";
import CustomerBookings from "./CustomerBookings.jsx";
import CustomerHome from "./CustomerHome.jsx";
import ProviderDashboard from "./ProviderDashboard.jsx";
import ProviderProfile from "./ProviderProfile.jsx";
import SearchPage from "./SearchPage.jsx";
import ServiceDetails from "./ServiceDetails.jsx";

export default function WelcomePage({ signedInUser }) {
  const { location, navigate } = usePageNavigation();
  const sessionId = signedInUser?.session_id;
  const role = signedInUser?.role;
  const customerId = role === "customer" ? signedInUser.user_id : null;
  const page = pageFor(location.pathname, role);
  const { status, categories, retry } = useCategories(
    customerId || page.name === "inventory" ? sessionId : null,
  );
  const [search, setSearch] = useState(null);
  const [homeSession, setHomeSession] = useState(null);
  const [booking, setBooking] = useState(null);
  const [recoveringBooking, setRecoveringBooking] = useState(false);
  const [bookingHistoryVersion, setBookingHistoryVersion] = useState(0);
  const initialCategory = new URLSearchParams(location.search).get("category_id") ?? "";
  const isBookingPage = page.name === "booking";

  if (page.name === "home" && homeSession !== sessionId) setHomeSession(sessionId);
  if (page.name === "search" && (search?.sessionId !== sessionId || search.category !== initialCategory)) {
    setSearch({ category: initialCategory, sessionId });
  }
  if (booking && signedInUser && booking.customerId !== customerId) {
    setBooking(null);
    setRecoveringBooking(false);
  } else if (isBookingPage && !recoveringBooking && (booking?.id !== page.id || booking.customerId !== customerId)) {
    setBooking({ id: page.id, customerId });
  }

  const refreshBookings = useCallback(() => setBookingHistoryVersion((current) => current + 1), []);

  function openService(id) {
    navigate(`/services/${encodeURIComponent(id)}`);
  }

  function openProvider(id) {
    navigate(`/providers/${encodeURIComponent(id)}`);
  }

  function openBooking(service) {
    if (recoveryPath) {
      navigate(recoveryPath);
      return;
    }
    setBooking({ id: service.service_id, service, customerId });
    navigate(`/book/${encodeURIComponent(service.service_id)}`);
  }

  const bookingPath = booking && `/book/${encodeURIComponent(booking.id)}`;
  const recoveryPath = recoveringBooking ? bookingPath : undefined;
  const showBooking = isBookingPage && booking?.customerId === customerId && booking.id === page.id;
  const previousPage = location.state?.from;
  const previousName = previousPage ? pageFor(previousPage.split("?")[0], role).name : null;

  function goBack(fallback) {
    if (previousPage && !["/login", "/signup"].includes(previousPage.split("?")[0])) {
      window.history.back();
    } else {
      navigate(fallback, { replace: true });
    }
  }

  const showHistory = page.name === "bookings" || page.name === "bookingDetails";

  return (
    <AccountAccess page={page} location={location} navigate={navigate}
      categories={categories} categoryStatus={status} retryCategories={retry} recoveryPath={recoveryPath}>
      {customerId && homeSession === sessionId && (
        <div hidden={page.name !== "home"}>
          <CustomerHome key={sessionId} categories={categories} categoryStatus={status} retryCategories={retry} navigate={navigate} />
        </div>
      )}
      {customerId && search?.sessionId === sessionId && (
        <div hidden={page.name !== "search"}>
          <SearchPage key={`${sessionId}-${search.category}`} initialCategory={search.category}
            categories={categories} categoryStatus={status} onViewService={openService} onViewProvider={openProvider} />
        </div>
      )}
      {page.name === "service" && (
        <section className="service-listing detail-page" aria-labelledby="service-page-title">
          <ServiceDetails key={page.id} serviceId={page.id} titleId="service-page-title"
            backLabel={previousName === "provider" ? "Back to Provider" : "Back to Services"}
            onBack={() => goBack("/search")} onViewProvider={openProvider} onStartBooking={openBooking} />
        </section>
      )}
      {page.name === "provider" && (
        <section className="service-listing detail-page" aria-labelledby="provider-page-title">
          <ProviderProfile key={page.id} providerId={page.id} titleId="provider-page-title"
            backLabel={previousName === "service" ? "Back to Service Details" : "Back to Providers"}
            onBack={() => goBack("/search")} onViewService={openService} />
        </section>
      )}
      {booking && (showBooking || recoveringBooking) && (
        <BookingPage key={`${booking.customerId}-${booking.id}`} booking={booking} visible={showBooking}
          onBack={() => goBack(`/services/${encodeURIComponent(booking.id)}`)}
          onBookingCreated={refreshBookings} onRecoveryChange={setRecoveringBooking} />
      )}
      {isBookingPage && !showBooking && recoveryPath && (
        <section className="service-listing">
          <h2>Finish your previous booking</h2>
          <p>Your last booking request is still being resolved.</p>
          <button className="refresh-button" type="button" onClick={() => navigate(recoveryPath)}>Return to booking</button>
        </section>
      )}
      {showHistory && (
        <CustomerBookings key={sessionId} visible historyVersion={bookingHistoryVersion}
          bookingId={page.id} onOpenBooking={(id) => navigate(`/bookings/${encodeURIComponent(id)}`)}
          onBack={() => goBack("/bookings")} />
      )}
      {page.name === "dashboard" && <ProviderDashboard navigate={navigate} />}
      {page.name === "requests" && (
        <section className="page-heading">
          <h1>Booking Requests</h1>
          <p>A list of incoming bookings isn’t available yet.</p>
        </section>
      )}
    </AccountAccess>
  );
}
