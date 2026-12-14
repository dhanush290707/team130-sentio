import { useEffect, useId, useRef, useState } from 'react';
import { NavLink, useLocation, useNavigate } from 'react-router-dom';
import { ChevronDown, LogOut, Menu, ShieldCheck, X } from 'lucide-react';
import SentioMark from '../assets/SentioMark.jsx';
import { useAuth } from '../hooks/useAuth.js';
import './Navbar.css';

const NAV_ITEMS = [
  { to: '/overview', label: 'Overview' },
  { to: '/workspace', label: 'Workspace' },
  { to: '/insights', label: 'Insights' },
];

export default function Navbar() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const [profileOpen, setProfileOpen] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);

  const profileMenuId = useId();
  const mobileDrawerId = useId();
  const profileRef = useRef(null);
  const profileTriggerRef = useRef(null);

  useEffect(() => {
    setMobileOpen(false);
    setProfileOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    if (!profileOpen) return;

    const handleClickOutside = (event) => {
      if (profileRef.current && !profileRef.current.contains(event.target)) {
        setProfileOpen(false);
      }
    };

    const handleKeyDown = (event) => {
      if (event.key === 'Escape') {
        setProfileOpen(false);
        profileTriggerRef.current?.focus();
      }
    };

    document.addEventListener('mousedown', handleClickOutside);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [profileOpen]);

  const handleLogout = async () => {
    setLoggingOut(true);
    try {
      await logout();
      navigate('/login', { replace: true });
    } finally {
      setLoggingOut(false);
    }
  };

  const displayName = user?.display_name || user?.username || 'Coordinator';
  const initials = displayName
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() || '')
    .join('') || 'SC';

  return (
    <header className="site-header">
      <div className="header-inner">
        <div className="header-left">
          <NavLink to="/overview" className="brand-link" aria-label="Sentio home">
            <SentioMark size={28} />
            <span>Sentio</span>
          </NavLink>

          <nav className="primary-nav" aria-label="Primary">
            <ul className="nav-list">
              {NAV_ITEMS.map((item) => (
                <li key={item.to}>
                  <NavLink to={item.to} className="nav-link">
                    {item.label}
                  </NavLink>
                </li>
              ))}
            </ul>
          </nav>
        </div>

        <div className="header-right">
          <span
            className="badge badge-amber sandbox-badge-desktop"
            title="All student records in this workspace are synthetic."
          >
            <ShieldCheck size={13} aria-hidden="true" />
            Sandbox environment · Synthetic data
          </span>

          <div className="profile-wrapper" ref={profileRef}>
            <button
              ref={profileTriggerRef}
              type="button"
              className="profile-trigger"
              aria-haspopup="menu"
              aria-expanded={profileOpen}
              aria-controls={profileMenuId}
              onClick={() => setProfileOpen((prev) => !prev)}
            >
              <span className="profile-avatar" aria-hidden="true">
                {initials}
              </span>
              <span className="profile-name">{displayName}</span>
              <ChevronDown size={15} aria-hidden="true" />
            </button>

            {profileOpen && (
              <div
                id={profileMenuId}
                className="profile-menu"
                role="menu"
                aria-label="Coordinator account menu"
              >
                <div className="profile-meta">
                  <div className="profile-meta-name">{displayName}</div>
                  <div className="profile-meta-role">
                    @{user?.username} · {user?.role || 'coordinator'}
                  </div>
                </div>
                <button
                  type="button"
                  role="menuitem"
                  className="profile-logout-btn"
                  disabled={loggingOut}
                  onClick={handleLogout}
                >
                  <LogOut size={15} aria-hidden="true" />
                  <span>{loggingOut ? 'Signing out…' : 'Sign out'}</span>
                </button>
              </div>
            )}
          </div>

          <button
            type="button"
            className="mobile-menu-toggle"
            aria-expanded={mobileOpen}
            aria-controls={mobileDrawerId}
            aria-label={mobileOpen ? 'Close navigation menu' : 'Open navigation menu'}
            onClick={() => setMobileOpen((prev) => !prev)}
          >
            {mobileOpen ? <X size={18} aria-hidden="true" /> : <Menu size={18} aria-hidden="true" />}
          </button>
        </div>
      </div>

      <div id={mobileDrawerId} className={`mobile-drawer ${mobileOpen ? 'is-open' : ''}`}>
        <nav aria-label="Mobile navigation">
          <ul className="mobile-nav-list">
            {NAV_ITEMS.map((item) => (
              <li key={item.to}>
                <NavLink to={item.to} className="mobile-nav-link">
                  {item.label}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
        <div className="mobile-drawer-footer">
          <span className="badge badge-amber">
            <ShieldCheck size={13} aria-hidden="true" />
            Sandbox environment · Synthetic data
          </span>
        </div>
      </div>
    </header>
  );
}
