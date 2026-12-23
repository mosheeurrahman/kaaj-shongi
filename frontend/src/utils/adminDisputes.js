export const disputeEventLabels = {
  responded: "Provider responded",
  submitted: "Dispute submitted",
  images_added: "Supporting images added",
  review_started: "Review started",
  review_decided: "Decision recorded",
  rework_started: "Additional work started",
};
export const disputeActorLabels = { admin: "Administrator", customer: "Customer", provider: "Provider" };

export const disputeStatuses = {
  awaiting_provider_response: "Awaiting provider response",
  refund_pending: "Refund pending",
  pending: "Ready for review",
  under_review: "Under Review",
  resolved: "Resolved",
  rejected: "Rejected",
};

export const settlementOptions = {
  no_refund: "No refund",
  partial_refund: "Partial refund",
  full_refund: "Full refund",
};

export const disputeResolutions = {
  ...settlementOptions,
  resume_completion: "Resume Completion",
  rework_required: "Require Additional Work",
  refund_referral: "Refer for Refund",
  dismissed: "Reject Dispute",
};

export function disputeStatusLabel(status) {
  return Object.hasOwn(disputeStatuses, status) ? disputeStatuses[status] : "Unknown";
}

export function disputeResolutionLabel(resolution) {
  return Object.hasOwn(disputeResolutions, resolution) ? disputeResolutions[resolution] : "Unknown";
}

// Parse decimal text before comparing with the server's integer poisha limits.
export function partialRefundPoisha(amount, dispute) {
  if (!/^\d+(?:\.\d{1,2})?$/.test(amount)) return null;
  const [whole, fraction = ""] = amount.split(".");
  const poisha = Number(whole) * 100 + Number(fraction.padEnd(2, "0"));
  if (!Number.isSafeInteger(poisha) || poisha <= 0 || poisha > dispute.partial_limit_poisha
      || poisha >= dispute.total_amount_poisha) return null;
  return poisha;
}
