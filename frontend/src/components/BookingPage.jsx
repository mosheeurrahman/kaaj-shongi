import { useEffect, useState } from "react";
import { apiRequest } from "../services/api.js";
import BookingForm from "./BookingForm.jsx";

export default function BookingPage({ booking, visible, onBack, onBookingCreated, onRecoveryChange }) {
  const [result, setResult] = useState({ status: "loading" });
  const [attempt, setAttempt] = useState(0);
  const { id, service, customerId } = booking;
  const selectedService = service ?? result.service;
  const titleId = "booking-page-title";

  useEffect(() => {
    if (service || !visible) return;
    const controller = new AbortController();

    async function loadService() {
      try {
        const details = await apiRequest(`/api/services/${encodeURIComponent(id)}`, {
          signal: controller.signal, cache: "no-store",
        });
        if (details?.service_id !== id) throw new Error("Invalid service details response");
        if (!controller.signal.aborted) setResult({ status: "loaded", service: details });
      } catch (error) {
        if (!controller.signal.aborted) setResult({ status: error?.status === 404 ? "not-found" : "error" });
      }
    }

    void loadService();
    return () => controller.abort();
  }, [attempt, id, service, visible]);

  return (
    <section className="service-listing" hidden={!visible} aria-labelledby={titleId}>
      {selectedService ? (
        <BookingForm service={selectedService} customerId={customerId} titleId={titleId} onBack={onBack}
          onBookingCreated={onBookingCreated} onRecoveryChange={onRecoveryChange} />
      ) : (
        <>
          <button className="refresh-button" type="button" onClick={onBack}>Back to Services</button>
          <h2 id={titleId}>Book a service</h2>
          {result.status === "loading" && <p role="status">Loading the service…</p>}
          {result.status === "not-found" && <p role="status">This service is no longer available.</p>}
          {result.status === "error" && (
            <>
              <p role="alert">Couldn’t load the service.</p>
              <button className="refresh-button" type="button" onClick={() => {
                setResult({ status: "loading" });
                setAttempt((previous) => previous + 1);
              }}>Try again</button>
            </>
          )}
        </>
      )}
    </section>
  );
}
