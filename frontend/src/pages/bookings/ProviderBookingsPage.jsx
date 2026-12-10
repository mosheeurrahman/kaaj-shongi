
import "./ProviderBookingsPage.css";

export default function ProviderBookingsPage() {
  return (
    <main className="provider-bookings">
      <section className="provider-bookings__heading">
        <p className="provider-bookings__eyebrow">
          PROVIDER WORKSPACE
        </p>
        <h1>My Bookings</h1>
        <p>
          Manage your service booking requests and keep track
          of your work.
        </p>
      </section>

      <section className="provider-bookings__empty">
        <div className="provider-bookings__icon">
          <span>▤</span>
        </div>

        <h2>Booking Management</h2>

        <p>
          Your booking requests will appear here. Booking
          management will be connected once the backend
          integration is ready.
        </p>
      </section>
    </main>
  );
}
