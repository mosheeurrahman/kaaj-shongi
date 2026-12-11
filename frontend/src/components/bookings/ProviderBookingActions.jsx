import BookingActions from "./BookingActions.jsx";

const actionsByStatus = { pending: ["accept", "decline"], accepted: ["cancel"] };

export default function ProviderBookingActions({ status, ...props }) {
  return <BookingActions {...props} available={actionsByStatus[status]} />;
}
