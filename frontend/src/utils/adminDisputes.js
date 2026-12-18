export const disputeStatuses = {
  pending: "Pending",
  under_review: "Under Review",
  resolved: "Resolved",
  rejected: "Rejected",
};

export const disputeResolutions = {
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
