import BookingActions from "./BookingActions.jsx";

const cancellation = ["cancel"];

export default function CustomerBookingActions({ status, ...props }) {
  if (status !== "pending" && status !== "accepted") return null;
  return <BookingActions {...props} available={cancellation} />;
}
