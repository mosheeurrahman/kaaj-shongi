export const MAX_DISPUTE_DESCRIPTION = 4000;

export function isOpenBookingDispute(dispute) {
  return ["awaiting_provider_response", "pending", "under_review", "refund_pending"].includes(dispute?.status);
}

export function canSubmitBookingDispute(bookingStatus, completion, disputes) {
  return bookingStatus === "awaiting_otp" && completion?.status === "awaiting_otp"
    && completion.dispute_active === false && !completion.dispute_restricted && Boolean(disputes) && !disputes.some(isOpenBookingDispute);
}
