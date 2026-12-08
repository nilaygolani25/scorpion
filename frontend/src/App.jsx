import React, { useEffect, useRef, useState } from "react";
import { BrowserRouter, Link, Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { LineChart, Shield, User } from "lucide-react";
import scorpionLogo from "./assets/scorpion-logo.png";
import UserAnalyzerPage from "./pages/UserAnalyzerPage";
import AdminPage from "./pages/AdminPage";

function Shell({ children }) {
  const location = useLocation();
  const navigate = useNavigate();
  const isAdmin = location.pathname.startsWith("/admin");
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef(null);

  useEffect(() => {
    const handleOutsideClick = (e) => {
      if (menuRef.current && !menuRef.current.contains(e.target)) {
        setMenuOpen(false);
      }
    };
    const handleEsc = (e) => {
      if (e.key === "Escape") setMenuOpen(false);
    };
    document.addEventListener("mousedown", handleOutsideClick);
    document.addEventListener("keydown", handleEsc);
    return () => {
      document.removeEventListener("mousedown", handleOutsideClick);
      document.removeEventListener("keydown", handleEsc);
    };
  }, []);

  const goTo = (path) => {
    setMenuOpen(false);
    navigate(path);
  };

  return (
    <div className={`app-shell ${!isAdmin ? "theme-user" : ""}`}>
      <header className="topbar">
        <Link to="/" className="topbar-brand-link">
          <img
            src={scorpionLogo}
            alt="SCORPION logo"
            className="topbar-scorpion-svg"
            style={{ width: "38px", height: "38px", objectFit: "contain", display: "block" }}
          />
          <div>
            <div className="topbar-brand-name">SCORPION</div>
            <div className="topbar-live-sub">
              <span className="live-dot" style={{ background: "#10b981", width: "6px", height: "6px" }} />
              <span>LIVE TERMINAL v2.1</span>
            </div>
          </div>
        </Link>

        <div className="profile-menu-wrap" ref={menuRef}>
          <button
            type="button"
            className={`profile-icon-btn ${menuOpen ? "open" : ""}`}
            onClick={() => setMenuOpen((prev) => !prev)}
            aria-label="Account & Navigation Menu"
            aria-expanded={menuOpen}
          >
            <User size={18} />
          </button>

          {menuOpen && (
            <div className="profile-dropdown">
              <button
                type="button"
                className={`profile-menu-item ${!isAdmin ? "active" : ""}`}
                onClick={() => goTo("/")}
              >
                <LineChart size={16} />
                <span>Analyzer</span>
              </button>
              <button
                type="button"
                className={`profile-menu-item ${isAdmin ? "active" : ""}`}
                onClick={() => goTo("/admin")}
              >
                <Shield size={16} />
                <span>Admin</span>
              </button>
            </div>
          )}
        </div>
      </header>
      <main className="container" style={{ position: "relative", zIndex: 1 }}>
        {children}
      </main>
    </div>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <Shell>
        <Routes>
          <Route path="/" element={<UserAnalyzerPage />} />
          <Route path="/admin" element={<AdminPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Shell>
    </BrowserRouter>
  );
}
