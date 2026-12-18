export const MAX_DISPUTE_DESCRIPTION = 4000;

export function isOpenBookingDispute(dispute) {
  return dispute?.status === "pending" || dispute?.status === "under_review";
}

export function canSubmitBookingDispute(bookingStatus, completion, disputes) {
  return bookingStatus === "awaiting_otp" && completion?.status === "awaiting_otp"
    && completion.dispute_active === false && Boolean(disputes) && !disputes.some(isOpenBookingDispute);
}

export function canRetryDisputeImages(dispute, retry, capacity) {
  return isOpenBookingDispute(dispute) && retry?.disputeId === dispute.dispute_id
    && retry.attachmentCount === dispute.attachments.length && retry.files.length <= capacity;
}
