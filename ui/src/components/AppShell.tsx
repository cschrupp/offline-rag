import { useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { Info, Settings } from "lucide-react";
import { useGoldLabRole } from "../features/goldLab/useGoldLabRole";
import { AboutDialog } from "./AboutDialog";

export function AppShell() {
  const [navOpen, setNavOpen] = useState(false);
  const [aboutOpen, setAboutOpen] = useState(false);

  const { pathname } = useLocation();
  const inGoldLab = pathname.startsWith("/gold-lab");
  const role = useGoldLabRole(inGoldLab);
  const reviewer = role.data?.review_only === true;
  const qualification = inGoldLab && import.meta.env.VITE_SENECA_QUALIFICATION === "1";

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">
        Skip to content
      </a>
      <header className="app-header">
        <div className="app-header-inner">
          <NavLink to={reviewer ? "/gold-lab/assignments" : "/"} className="brand" onClick={() => setNavOpen(false)}>
            <span className="brand-mark" aria-hidden="true">
              <img src="/favicon.svg" alt="" width={28} height={28} />
            </span>
            <span className="brand-text">
              <span className="brand-name">Seneca</span>
              <span className="brand-descriptor">{reviewer ? "Offline expert review" : "Grounded knowledge workspace"}</span>
              {qualification ? <small>{reviewer ? "Reviewer · Review-only installation" : "Scientist · Portable Review candidate"} · Build{" "}
                {import.meta.env.VITE_SENECA_SOURCE_SHA?.slice(0, 12)} · Port {window.location.port}</small> : null}
            </span>
          </NavLink>
          <button
            type="button"
            className="nav-toggle"
            aria-expanded={navOpen}
            aria-controls="primary-navigation"
            onClick={() => setNavOpen((open) => !open)}
          >
            Menu
          </button>
          <nav
            id="primary-navigation"
            className={`primary-nav${navOpen ? " open" : ""}`}
            aria-label="Primary"
          >
            {reviewer ? <NavLink to="/gold-lab/assignments" onClick={() => setNavOpen(false)}>My review assignments</NavLink> : <>
            <NavLink to="/" end onClick={() => setNavOpen(false)}>
              Overview
            </NavLink>
            <NavLink to="/workspaces" onClick={() => setNavOpen(false)}>
              Workspaces
            </NavLink>
            <NavLink to="/gold-lab" onClick={() => setNavOpen(false)}>
              Gold Lab
            </NavLink>
            <NavLink to="/engineering" onClick={() => setNavOpen(false)}>
              Engineering
            </NavLink>
            <NavLink
              to="/settings"
              className="nav-settings"
              onClick={() => setNavOpen(false)}
              aria-label="Settings"
            >
              <Settings size={18} aria-hidden="true" />
              <span>Settings</span>
            </NavLink>
            <button
              type="button"
              className="nav-about"
              aria-haspopup="dialog"
              aria-label="About"
              onClick={() => {
                // Keep mobile nav open while About is open so the trigger
                // remains visible for ModalDialog focus restoration (F001).
                setAboutOpen(true);
              }}
            >
              <Info size={18} aria-hidden="true" />
              <span>About</span>
            </button>
            </>}
          </nav>
        </div>
      </header>
      <main id="main-content" className="app-main">
        <Outlet context={{ reviewer }} />
      </main>
      <AboutDialog open={aboutOpen} onClose={() => setAboutOpen(false)} />
    </div>
  );
}
