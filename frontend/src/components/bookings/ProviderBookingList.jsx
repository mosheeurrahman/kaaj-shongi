import { Fragment } from "react";
import { Link } from "react-router-dom";
import { bookingStatusLabel, formatBookingAmount } from "../../utils/bookingFormatting.js";
import BookingSlotDisplay from "./BookingSlotDisplay.jsx";
import BookingStatus from "./BookingStatus.jsx";
import ProviderBookingActions from "./ProviderBookingActions.jsx";

function BookingPagination({ page, pages, onPageChange }) {
  const visiblePages = [...new Set([1, page - 1, page, page + 1, pages])]
    .filter((number) => number >= 1 && number <= pages)
    .sort((first, second) => first - second);

  return (
    <nav className="booking-management__pagination" aria-label="Booking pages">
      <button type="button" className="booking-management__button" disabled={page <= 1} onClick={() => onPageChange(page - 1)}>
        Previous
      </button>
      {visiblePages.map((number, index) => (
        <Fragment key={number}>
          {index > 0 && number - visiblePages[index - 1] > 1 && <span aria-hidden="true">…</span>}
          <button
            type="button"
            className="booking-management__button"
            aria-label={`Page ${number}`}
            aria-current={number === page ? "page" : undefined}
            onClick={() => onPageChange(number)}
          >
            {number}
          </button>
        </Fragment>
      ))}
      <button type="button" className="booking-management__button" disabled={page >= pages} onClick={() => onPageChange(page + 1)}>
        Next
      </button>
    </nav>
  );
}

export default function ProviderBookingList({ data, status, search, onPageChange, onBookingResult, onAccessDenied, returnFocusRef }) {
  const { bookings, page, limit, total, total_pages: pages } = data;
  const first = bookings.length ? (page - 1) * limit + 1 : 0;
  const last = bookings.length ? first + bookings.length - 1 : 0;

  return (
    <>
      {bookings.length === 0 ? (
        <p>{status === "all" ? "No bookings have been assigned to you yet." : `No bookings match the ${bookingStatusLabel(status)} filter.`}</p>
      ) : (
        <ul className="booking-management__list">
          {bookings.map((booking) => (
            <li key={booking.booking_id} className="booking-management__list-item">
              <Link className="booking-management__row" to={{ pathname: booking.booking_id, search }}>
                <div>
                  <h3>{booking.customer_name || "Customer"}</h3>
                  <p>{booking.service_count} {booking.service_count === 1 ? "service" : "services"}</p>
                </div>
                <div>
                  <BookingSlotDisplay date={booking.appointment_date} slots={booking.slot_numbers} />
                  <p>{booking.service_address}</p>
                </div>
                <div className="booking-management__row-end">
                  <BookingStatus status={booking.status} />
                  <strong>{formatBookingAmount(booking.final_total)}</strong>
                  <span className="booking-management__details-link">View Details</span>
                </div>
              </Link>
              <ProviderBookingActions booking={booking}
                bookingId={booking.booking_id}
                status={booking.status}
                returnFocusRef={returnFocusRef}
                onResult={onBookingResult}
                onAccessDenied={onAccessDenied}
              />
            </li>
          ))}
        </ul>
      )}
      <div className="booking-management__page-footer">
        <p role="status">
          {`Showing ${first}–${last} of ${total} bookings`}
          {pages > 0 && ` · Page ${page} of ${pages}`}
        </p>
        <BookingPagination page={page} pages={pages} onPageChange={onPageChange} />
      </div>
    </>
  );
}
