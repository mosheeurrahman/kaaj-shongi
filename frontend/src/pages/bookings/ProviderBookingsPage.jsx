import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import BookingActionNotice from "../../components/bookings/BookingActionNotice.jsx";
import BookingRequestError from "../../components/bookings/BookingRequestError.jsx";
import BookingSummaryCards from "../../components/bookings/BookingSummaryCards.jsx";
import ProviderBookingList from "../../components/bookings/ProviderBookingList.jsx";
import { useBookingRequest } from "../../hooks/useBookingRequest.js";
import { BOOKING_STATUSES, getBookingSummary, getProviderBookingRequests } from "../../services/bookingRequestService.js";
import { bookingStatusLabel } from "../../utils/bookingFormatting.js";
import "./ProviderBookingsPage.css";

function listingParams(status, page) {
  const params = new URLSearchParams();
  if (status !== "all") params.set("status", status);
  if (page !== 1) params.set("page", page);
  return params;
}

export default function ProviderBookingsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [notice, setNotice] = useState(null);
  const bookingsHeading = useRef(null);
  const selectedStatus = searchParams.get("status");
  const status = BOOKING_STATUSES.includes(selectedStatus) ? selectedStatus : "all";
  const selectedPage = Number(searchParams.get("page"));
  const page = Number.isSafeInteger(selectedPage) && selectedPage > 0 ? selectedPage : 1;

  const summary = useBookingRequest(getBookingSummary, { keepData: true });
  const loadList = useCallback((signal) => getProviderBookingRequests({ status, page }, signal), [status, page]);
  const list = useBookingRequest(loadList);
  const lastPage = list.data ? Math.max(1, list.data.total_pages) : null;
  const needsPageCorrection = lastPage !== null && page > lastPage;

  useEffect(() => {
    if (needsPageCorrection) {
      setSearchParams(listingParams(status, lastPage), { replace: true, preventScrollReset: true });
    }
  }, [lastPage, needsPageCorrection, setSearchParams, status]);

  function goToPage(nextPage) {
    if (lastPage !== null && nextPage >= 1 && nextPage <= lastPage && nextPage !== page) {
      setSearchParams(listingParams(status, nextPage), { preventScrollReset: true });
    }
  }

  function handleBookingResult(result) {
    setNotice(result);
    list.retry();
    summary.retry();
  }

  return (
    <div className="provider-bookings-page booking-management">
      <BookingActionNotice notice={notice} />
      <BookingSummaryCards request={summary} />

      <section className="booking-management__panel" aria-labelledby="bookings-heading">
        <div className="booking-management__section-heading">
          <h2 id="bookings-heading" ref={bookingsHeading} tabIndex={-1}>Bookings</h2>
          <label className="booking-management__filter">
            Status
            <select
              value={status}
              onChange={(event) => {
                setSearchParams(listingParams(event.target.value, 1), { preventScrollReset: true });
              }}
            >
              <option value="all">All</option>
              {BOOKING_STATUSES.map((option) => (
                <option key={option} value={option}>{bookingStatusLabel(option)}</option>
              ))}
            </select>
          </label>
        </div>
        {(list.isLoading || needsPageCorrection) && <p role="status">Loading bookings…</p>}
        {list.error && (
          <BookingRequestError error={list.error} fallback="Could not load your booking requests." onRetry={list.retry} />
        )}
        {list.data && !needsPageCorrection && (
          <ProviderBookingList
            data={list.data}
            status={status}
            search={searchParams.toString()}
            onPageChange={goToPage}
            onBookingResult={handleBookingResult}
            returnFocusRef={bookingsHeading}
          />
        )}
      </section>
    </div>
  );
}
