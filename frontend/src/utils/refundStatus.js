export const refundStatusLabels = {
  pending: "Awaiting review",
  approved: "Approved",
  rejected: "Rejected",
  processing: "Processing with Stripe",
  succeeded: "Refunded",
  failed: "Refund failed",
};

export function refundStatusLabel(status) {
  return refundStatusLabels[status] ?? "Unknown status";
}
