const pdfLabels = {
  pending: "Preparing PDF",
  rendering: "Generating PDF",
  ready: "PDF ready",
  failed: "PDF generation failed",
};

const emailLabels = {
  queued: "Email queued",
  sending: "Sending email",
  accepted: "Email accepted by Gmail",
  failed: "Email failed",
  uncertain: "Email status uncertain",
};

export default function InvoiceStatus({ pdfStatus, emailStatus }) {
  return (
    <div className="customer-invoices__statuses">
      <span className="customer-invoices__status" data-status={pdfStatus}>
        {pdfLabels[pdfStatus] ?? "PDF status unavailable"}
      </span>
      <span className="customer-invoices__status" data-status={emailStatus}>
        {emailLabels[emailStatus] ?? "Awaiting email"}
      </span>
    </div>
  );
}
