import { useEffect, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { useAuth } from "../../hooks/useAuth.js";
import { getLandingPath } from "../../routes/landingPath.js";
import "./AboutPage.css";

const capabilities = [
  {
    title: "Intelligent Service Discovery",
    description: "Describe the job to our AI assistant or search nearby services by location, price and rating.",
    icon: <><circle cx="10" cy="10" r="7" /><path d="m15 15 6 6M7 10h6m-3-3v6" /></>,
  },
  {
    title: "Convenient Booking and Scheduling",
    description: "Choose several services from one provider, pick available time slots and review the total before you book.",
    icon: <><rect x="3" y="5" width="18" height="16" rx="3" /><path d="M7 3v4m10-4v4M3 10h18m-12 5 2 2 4-4" /></>,
  },
  {
    title: "Trust and Transparency",
    description: "Compare reviews and verified profiles, follow the job’s progress and confirm completion with a one-time code.",
    icon: <path d="M12 2 4 5v6c0 5 3 8 8 11 5-3 8-6 8-11V5zM8.5 12l2.5 2.5 5-5" />,
  },
  {
    title: "Professional Service Management",
    description: "Showcase your work, manage requests and availability, and track earnings from your provider dashboard.",
    icon: <><rect x="2" y="7" width="20" height="14" rx="3" /><path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M2 12q10 4 20 0m-10 1v3" /></>,
  },
];

const team = [
  {
    name: "Moshe-Ur Rahman", role: "Team Lead · Developer", photo: "mosheeur.webp",
    linkedin: "https://www.linkedin.com/in/mosheeurrahman/",
    github: "https://github.com/mosheeurrahman",
  },
  {
    name: "Tanvir Hasan", role: "Developer", photo: "tanvir.jpg",
    linkedin: "https://www.linkedin.com/in/tanvir-hasan-92a73421b/",
    github: "https://github.com/Tanvir8th",
  },
  {
    name: "Muhtasim Fuad", role: "Developer", photo: "fuad.jpg",
    linkedin: "https://www.linkedin.com/in/real-muhtasim-fuad/",
    github: "https://github.com/mfd-7",
  },
  {
    name: "Pushpita Rahman", role: "Developer", photo: "pushpita.jpg",
    linkedin: "https://www.linkedin.com/in/pushpita-rahman-48b459294/",
    github: "https://github.com/Pushpitaaaa",
  },
];

const email = "mosheeurrahman76@gmail.com";

function TeamMemberCard({ member }) {
  const [missing, setMissing] = useState(false);
  const { name, role, photo, linkedin, github } = member;

  return (
    <article className="about-card">
      <div className="about-portrait">
        {missing ? <span aria-hidden="true">{name.split(" ").map((word) => word[0]).join("")}</span> : (
          <img src={`/images/team/${photo}`} alt={name} loading="lazy" onError={() => setMissing(true)} />
        )}
      </div>
      <div className="about-card__body">
        <h3>{name}</h3>
        <p>{role}</p>
        <div className="about-profiles">
          <a href={linkedin} target="_blank" rel="noopener noreferrer" aria-label={`${name} on LinkedIn`}>LinkedIn ↗</a>
          {github && <a href={github} target="_blank" rel="noopener noreferrer" aria-label={`${name} on GitHub`}>GitHub ↗</a>}
        </div>
      </div>
    </article>
  );
}

export default function AboutPage() {
  const { account } = useAuth();
  const portal = getLandingPath(account?.role);
  const { hash, key } = useLocation();

  useEffect(() => {
    if (hash === "#team" || hash === "#contact") {
      document.getElementById(hash.slice(1))?.scrollIntoView();
    } else {
      window.scrollTo(0, 0);
    }
  }, [hash, key]);

  return (
    <div className="about-page">
      <header className="about-header">
        <nav className="about-wrap" aria-label="Main">
          <Link to="/" className="about-brand">
            <img src="/KaajShongi_logo.png" alt="KaajShongi" width="1448" height="1086" />
          </Link>
          <Link to="/">Home</Link>
          <Link to="/about" aria-current="page">About Us</Link>
          <Link className="about-button" to={portal ?? "/login"}>{portal ? "Back to Portal" : "Sign In"}</Link>
        </nav>
      </header>
      <main>
        <section className="about-wrap about-intro" aria-labelledby="about-title">
          <div className="about-hero">
            <div>
              <p className="about-label">About KaajShongi</p>
              <h1 id="about-title">The right people for the work that <em>matters.</em></h1>
              <p>KaajShongi connects customers with local service professionals through a convenient, intelligent and transparent digital marketplace.</p>
              <div className="about-actions">
                <Link className="about-button" to="#team">Meet our team ↓</Link>
                <Link to="#contact">Get in touch</Link>
              </div>
            </div>
            <img src="/about/hero.webp" width="1672" height="941" fetchPriority="high"
              alt="A KaajShongi service professional and a customer shaking hands at a front door" />
          </div>
          <h2>Local services, made simpler</h2>
          <p>Our goal is to make it easy to find the right help close to home and give professionals the tools to manage their work and build a reputation with every job.</p>
          <div className="about-grid">
            {capabilities.map(({ title, description, icon }) => (
              <article key={title} className="about-card about-card__body">
                <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor"
                  strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">{icon}</svg>
                <h3>{title}</h3>
                <p>{description}</p>
              </article>
            ))}
          </div>
        </section>
        <section className="about-team" id="team" aria-labelledby="team-title">
          <div className="about-wrap">
            <h2 id="team-title">Our Team</h2>
            <p>Meet the people building KaajShongi.</p>
            <div className="about-grid">
              {team.map((member) => <TeamMemberCard key={member.name} member={member} />)}
            </div>
          </div>
        </section>
        <section className="about-wrap about-contact" id="contact" aria-labelledby="contact-title">
          <h2 id="contact-title">Get in Touch</h2>
          <p>Have a question, suggestion or business opportunity? We would love to hear from you.</p>
          <a href={`mailto:${email}`}>{email}</a>
        </section>
      </main>
    </div>
  );
}
