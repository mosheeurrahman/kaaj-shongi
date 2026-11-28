import BackendStatus from "./BackendStatus.jsx";

export default function WelcomePage() {
  return (
    <main className="welcome" aria-labelledby="welcome-title">
      <div className="welcome-content">
        <img
          className="brand-logo"
          src={`${import.meta.env.BASE_URL}KaajShongi_logo.png`}
          alt="KaajShongi"
          width="1536"
          height="1024"
        />
        <h1 id="welcome-title">Welcome to <span>KaajShongi</span></h1>
        <p className="welcome-subtitle">
          Connecting you with trusted service professionals.
        </p>
        <BackendStatus />
      </div>
    </main>
  );
}
