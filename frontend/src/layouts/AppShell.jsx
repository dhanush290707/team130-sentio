import { Outlet } from 'react-router-dom';
import Navbar from '../components/Navbar.jsx';

export default function AppShell() {
  return (
    <div className="app-shell">
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>
      <Navbar />
      <main
        id="main-content"
        style={{
          maxWidth: 'var(--container-max)',
          margin: '0 auto',
          padding: 'var(--space-8) var(--space-6)',
        }}
      >
        <Outlet />
      </main>
    </div>
  );
}
