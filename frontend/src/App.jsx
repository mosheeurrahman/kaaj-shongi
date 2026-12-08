
import { Routes, Route } from "react-router-dom";
import LoginPage from "./components/LoginPage.jsx";
import "./App.css";
import SignupPage from "./components/SignupPage.jsx";

function BlankPage() {
  return null;
}



export default function App() {
  return (
    <Routes>
      <Route path="/" element={<BlankPage />} />
      <Route path="/login" element={<LoginPage />} />
      <Route path="/signup" element={<SignupPage />} />
      <Route path="/dashboard" element={<BlankPage />} />
    </Routes>
  );
}
