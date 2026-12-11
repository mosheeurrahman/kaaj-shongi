import "./BookingActions.css";

export default function BookingActionNotice({ notice }) {
  if (!notice) return null;
  return (
    <p className="booking-management__notice" role={notice.error ? "alert" : "status"}>
      {notice.message}
    </p>
  );
}
