import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import BookingActionNotice from "../../components/bookings/BookingActionNotice.jsx";
import BookingRequestError from "../../components/bookings/BookingRequestError.jsx";
import BookingSummaryCards from "../../components/bookings/BookingSummaryCards.jsx";
import ProviderBookingList from "../../components/bookings/ProviderBookingList.jsx";
import ProviderDailySchedule from "../../components/bookings/ProviderDailySchedule.jsx";
import { useBookingRequest } from "../../hooks/useBookingRequest.js";
import { BOOKING_STATUSES, getBookingSummary, getProviderBookingRequests } from "../../services/bookingRequestService.js";
import { getProviderDailySchedule } from "../../services/schedulingService.js";
import { bookingStatusLabel } from "../../utils/bookingFormatting.js";
import { isBookingAccessError } from "../../utils/bookingAccess.js";
import { bookingDateRange, isCalendarDate } from "../../utils/bookingSchedule.js";
import "./ProviderBookingsPage.css";

function listingParams(status, page, scheduleDate) {
  const params = new URLSearchParams();
  if (status !== "all") params.set("status", status);
  if (page !== 1) params.set("page", page);
  if (scheduleDate) params.set("scheduleDate", scheduleDate);
  return params;
}

export default function ProviderBookingsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [notice, setNotice] = useState(null);
  const [accessFailure, setAccessFailure] = useState(null);
  const bookingsHeading = useRef(null);
  const selectedStatus = searchParams.get("status");
  const status = BOOKING_STATUSES.includes(selectedStatus) ? selectedStatus : "all";
  const selectedPage = Number(searchParams.get("page"));
  const page = Number.isSafeInteger(selectedPage) && selectedPage > 0 ? selectedPage : 1;
  const storedScheduleDate = searchParams.get("scheduleDate");
  const scheduleDate = isCalendarDate(storedScheduleDate) ? storedScheduleDate : bookingDateRange().first;
  const loadSchedule = useCallback((signal) => getProviderDailySchedule(scheduleDate, signal), [scheduleDate]);
  const schedule = useBookingRequest(accessFailure ? null : loadSchedule);

  const summary = useBookingRequest(accessFailure ? null : getBookingSummary, { keepData: true });
  const loadList = useCallback((signal) => getProviderBookingRequests({ status, page }, signal), [status, page]);
  const list = useBookingRequest(accessFailure ? null : loadList);
  const accessError = accessFailure ?? [schedule.error, summary.error, list.error].find(isBookingAccessError);
  const lastPage = list.data ? Math.max(1, list.data.total_pages) : null;
  const needsPageCorrection = lastPage !== null && page > lastPage;

  if (accessError && !accessFailure) setAccessFailure(accessError);

  useEffect(() => {
    if (needsPageCorrection) {
      setSearchParams(listingParams(status, lastPage, storedScheduleDate), { replace: true, preventScrollReset: true });
    }
  }, [lastPage, needsPageCorrection, setSearchParams, status, storedScheduleDate]);

  function goToPage(nextPage) {
    if (lastPage !== null && nextPage >= 1 && nextPage <= lastPage && nextPage !== page) {
      setSearchParams(listingParams(status, nextPage, storedScheduleDate), { preventScrollReset: true });
    }
  }

  function handleBookingResult(result) {
    setNotice(result);
    list.retry();
    summary.retry();
    schedule.retry();
  }

  if (accessError) {
    return <BookingRequestError error={accessError} />;
  }

  return (
    <div className="provider-bookings-page booking-management booking-list-page">
      <h1>Booking management</h1>
      <BookingActionNotice notice={notice} />
      <BookingSummaryCards request={summary} />
      <ProviderDailySchedule key={scheduleDate} date={scheduleDate} request={schedule} search={searchParams.toString()}
        onDateChange={(value) => setSearchParams(listingParams(status, page, value), { preventScrollReset: true })} />

      <section className="booking-management__panel" aria-labelledby="bookings-heading">
        <div className="booking-management__section-heading">
          <h2 id="bookings-heading" ref={bookingsHeading} tabIndex={-1}>Bookings</h2>
          <label className="booking-management__filter">
            Status
            <select
              value={status}
              onChange={(event) => {
                setSearchParams(listingParams(event.target.value, 1, storedScheduleDate), { preventScrollReset: true });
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
            onAccessDenied={setAccessFailure}
            returnFocusRef={bookingsHeading}
          />
        )}
      </section>
    </div>
  );
}
