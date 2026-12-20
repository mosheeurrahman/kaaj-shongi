import { useCurrentTime } from "../../hooks/useCurrentTime.js";
import BookingActions from "./BookingActions.jsx";

const actionsByStatus = { pending: ["accept", "decline"], accepted: ["cancel"] };

export default function ProviderBookingActions({ status, booking, ...props }) {
  const now = useCurrentTime();
  if (status === "pending" && Date.parse(booking.appointment_at) <= now) {
    return <><p>Appointment start has passed.</p><BookingActions {...props} available={["decline"]} /></>;
  }
  return <BookingActions {...props} available={actionsByStatus[status]} />;
}
