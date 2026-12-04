import WelcomePage from "./components/WelcomePage.jsx";
import { useAuth } from "./auth/useAuth.js";
import "./App.css";

const currentYear = new Date().getFullYear();

export default function App() {
  const { status, user } = useAuth();
  const signedInUser = status === "authenticated" ? user : null;

  return (
    <div className="app">
      <WelcomePage signedInUser={signedInUser} />
      {signedInUser && (
        <footer className="site-footer">
          © {currentYear} KaajShongi
        </footer>
      )}
    </div>
  );
}
