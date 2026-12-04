import PageLink from "./PageLink.jsx";

const managementPages = [
  ["/account/profile", "My Profile", "Update the name, contact information and bio on your profile."],
  ["/account/services", "My Services", "Manage the services customers can find and book."],
  ["/account/portfolio", "My Portfolio", "Manage the Google Drive folder links on your services."],
  ["/account/booking-requests", "Booking Requests", "Check availability of incoming booking requests."],
];

export default function ProviderDashboard({ navigate }) {
  return (
    <>
      <header className="page-heading home-heading">
        <h1>Provider dashboard</h1>
        <p>Manage your profile, service offerings and portfolio.</p>
      </header>
      <ul className="management-list">
        {managementPages.map(([path, title, description]) => (
          <li key={path}>
            <PageLink to={path} navigate={navigate}>
              <h2>{title}</h2>
              <p>{description}</p>
            </PageLink>
          </li>
        ))}
      </ul>
    </>
  );
}
