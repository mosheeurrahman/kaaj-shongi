import { useId } from "react";
import { SERVICE_LIFECYCLE } from "../../services/bookingRequestService.js";
import { bookingStatusLabel, formatBookingTime, formatServiceDuration } from "../../utils/bookingFormatting.js";
import BookingRequestError from "./BookingRequestError.jsx";
import BookingSlotDisplay from "./BookingSlotDisplay.jsx";
import BookingStatus from "./BookingStatus.jsx";
import "./BookingHistoryTimeline.css";
import "./BookingLifecycle.css";

function ActivityEntry({ activity }) {
  const schedule = activity.schedule_change;
  return (
    <li>
      <div className="booking-management__section-heading">
        {schedule ? <strong>Appointment rescheduled</strong> : <BookingStatus status={activity.new_status} />}
        <time dateTime={activity.occurred_at}>{formatBookingTime(activity.occurred_at)}</time>
      </div>
      {activity.actor_role && <p>By {bookingStatusLabel(activity.actor_role).toLowerCase()}</p>}
      {activity.previous_status && <p>Previous status: {bookingStatusLabel(activity.previous_status)}</p>}
      {activity.reason && <p className="booking-management__history-reason">{activity.reason}</p>}
      {schedule && (
        <div className="booking-lifecycle__schedule-change">
          <div><strong>Previous appointment</strong><BookingSlotDisplay date={schedule.previous_appointment_date} slots={schedule.previous_slot_numbers} /></div>
          <div><strong>New appointment</strong><BookingSlotDisplay date={schedule.new_appointment_date} slots={schedule.new_slot_numbers} /></div>
        </div>
      )}
    </li>
  );
}

export default function BookingProgressTracker({ request, customer = false }) {
  const id = useId();
  const { data, error, isLoading, online, refresh } = request;
  const closed = data?.status === "declined" || data?.status === "cancelled";
  const currentStep = SERVICE_LIFECYCLE.indexOf(data?.status);
  const latestProviderUpdate = customer && data?.activities.findLast(
    (activity) => activity.activity_type === "status_changed" && activity.actor_role === "provider",
  );

  return (
    <section className="booking-lifecycle" aria-labelledby={id}>
      <div className="booking-lifecycle__heading">
        <h2 id={id}>Service progress</h2>
        {data && <span className="booking-lifecycle__muted">{online ? "Live updates" : "Live connection unavailable. Checking for updates."}</span>}
      </div>
      {isLoading && <p role="status">Loading service progress…</p>}
      {error && <BookingRequestError error={error} fallback="Could not load service progress." onRetry={refresh} />}
      {data && (
        <>
          {closed ? <p role="status" className="booking-lifecycle__closed">This booking was {data.status}.</p> : (
            <ol className="booking-lifecycle__steps" aria-label="Service lifecycle">
              {SERVICE_LIFECYCLE.map((stage, index) => {
                const state = index === currentStep ? "Current" : index < currentStep ? "Reached" : "Upcoming";
                return <li key={stage} data-state={state} aria-current={index === currentStep ? "step" : undefined}>
                  <strong>{bookingStatusLabel(stage)}</strong><span>{state}</span>
                </li>;
              })}
            </ol>
          )}
          {(data.started_at || data.completed_at) && (
            <dl className="booking-lifecycle__facts">
              {data.started_at && <div><dt>Actual start</dt><dd><time dateTime={data.started_at}>{formatBookingTime(data.started_at)}</time></dd></div>}
              {data.completed_at && <div><dt>Completed</dt><dd><time dateTime={data.completed_at}>{formatBookingTime(data.completed_at)}</time></dd></div>}
              {data.duration_seconds != null && <div><dt>Actual duration</dt><dd>{formatServiceDuration(data.duration_seconds)}</dd></div>}
            </dl>
          )}
          {customer && <div role="status" aria-live="polite">
            {latestProviderUpdate && <p className="booking-lifecycle__notice" key={latestProviderUpdate.activity_id}>
              Latest provider update: {bookingStatusLabel(latestProviderUpdate.new_status)} · {formatBookingTime(latestProviderUpdate.occurred_at)}
            </p>}
          </div>}
          <h3>Booking activity</h3>
          {data.activities.length === 0 ? <p>No booking activity has been recorded.</p> : (
            <ol className="booking-management__timeline">
              {data.activities.map((activity) => <ActivityEntry key={activity.activity_id} activity={activity} />)}
            </ol>
          )}
        </>
      )}
    </section>
  );
}
