import { Link } from "react-router-dom";
import "./Footer.css";

const year = new Date().getFullYear();

export default function Footer() {
  return (
    <footer className="site-footer">
      <div className="site-footer__inner">
        <div>
          <Link className="site-footer__brand" to="/">KaajShongi</Link>
          <p>Find local professionals and manage your bookings in one place.</p>
        </div>
        <nav aria-label="Footer">
          <Link to="/about">About Us</Link>
          <Link to="/about#team">Our Team</Link>
          <Link to="/about#contact">Contact</Link>
        </nav>
        <small>© {year} KaajShongi. All rights reserved.</small>
      </div>
    </footer>
  );
}
