import { useEffect, useState } from "react";
import { Link, NavLink, Route, Routes } from "react-router-dom";
import { api } from "./api";
import { Admin } from "./pages/Admin";
import { Leaderboard } from "./pages/Leaderboard";
import { PickSheet } from "./pages/PickSheet";

export function App() {
  const [aiEnabled, setAiEnabled] = useState(false);

  useEffect(() => {
    api
      .health()
      .then((h) => setAiEnabled(h.ai_enabled))
      .catch(() => setAiEnabled(false));
  }, []);

  return (
    <div className="app">
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <header className="topbar">
        <Link to="/" className="brand">
          <span aria-hidden="true">🏆</span> Fantasy League
        </Link>
        <nav aria-label="Main">
          <NavLink to="/" end>
            Picks
          </NavLink>
          <NavLink to="/leaderboard">Leaderboard</NavLink>
          <NavLink to="/admin">Admin</NavLink>
        </nav>
      </header>

      <main id="main" className="main">
        <Routes>
          <Route path="/" element={<PickSheet aiEnabled={aiEnabled} />} />
          <Route path="/events/:slug" element={<PickSheet aiEnabled={aiEnabled} />} />
          <Route path="/leaderboard" element={<Leaderboard />} />
          <Route path="/admin" element={<Admin />} />
          <Route
            path="*"
            element={
              <div className="empty">
                <h1>Page not found</h1>
                <Link to="/">Back to the pick sheet</Link>
              </div>
            }
          />
        </Routes>
      </main>

      <footer className="footer muted small">
        Fan-made fantasy league. Not affiliated with or endorsed by WWE.
      </footer>
    </div>
  );
}
