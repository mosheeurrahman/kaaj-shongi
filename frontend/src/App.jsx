import WelcomePage from "./components/WelcomePage.jsx";
import "./App.css";

const currentYear = new Date().getFullYear();

export default function App() {
  return (
    <div className="app">
      <WelcomePage />
      <footer className="site-footer">
        © {currentYear} KaajShongi
      </footer>
    </div>
  );
}
