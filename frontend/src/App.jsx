import { useEffect, useState } from "react";
import GraphBackground from "./components/GraphBackground";
import { getHealth } from "./services/api";
import "./App.css";

export default function App() {
  const [status, setStatus] = useState("checking");

  useEffect(() => {
    getHealth()
      .then(() => setStatus("online"))
      .catch(() => setStatus("offline"));
  }, []);

  return (
    <div className="app">
      <GraphBackground />
      <main className="hero">
        <h1>
          Welcome to <span>Tracodex</span>
        </h1>
        <p>
          Understand how code changes may affect your software project, before
          you ship them.
        </p>
        <div className={`status ${status}`}>
          <span className="dot" />
          {status === "checking" && "Connecting to API…"}
          {status === "online" && "API online"}
          {status === "offline" && "API offline (it may be waking up, retry in a minute)"}
        </div>
      </main>
    </div>
  );
}