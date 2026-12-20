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
