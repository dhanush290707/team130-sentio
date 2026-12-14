import { lazy, Suspense } from 'react';
import { QueryClientProvider } from '@tanstack/react-query';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { queryClient } from './api/queryClient.js';
import ProtectedRoute from './components/ProtectedRoute.jsx';
import { AuthProvider } from './context/AuthContext.jsx';
import AppShell from './layouts/AppShell.jsx';
import LoginPage from './pages/LoginPage.jsx';
import OverviewPage from './pages/OverviewPage.jsx';

const WorkspacePage = lazy(() => import('./pages/WorkspacePage.jsx'));
const InsightsPage = lazy(() => import('./pages/InsightsPage.jsx'));

function RouteLoadingFallback() {
  return (
    <div className="card" style={{ padding: 'var(--space-6)' }} aria-busy="true">
      <div className="skeleton-line" style={{ width: '35%', height: '22px', marginBottom: '12px' }} />
      <div className="skeleton-line" style={{ width: '65%', marginBottom: '20px' }} />
      <div className="skeleton-line" style={{ width: '100%', height: '140px' }} />
    </div>
  );
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AuthProvider>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route
              element={
                <ProtectedRoute>
                  <AppShell />
                </ProtectedRoute>
              }
            >
              <Route path="/overview" element={<OverviewPage />} />
              <Route
                path="/workspace"
                element={
                  <Suspense fallback={<RouteLoadingFallback />}>
                    <WorkspacePage />
                  </Suspense>
                }
              />
              <Route
                path="/insights"
                element={
                  <Suspense fallback={<RouteLoadingFallback />}>
                    <InsightsPage />
                  </Suspense>
                }
              />
              <Route path="/" element={<Navigate to="/overview" replace />} />
              <Route path="*" element={<Navigate to="/overview" replace />} />
            </Route>
          </Routes>
        </AuthProvider>
      </BrowserRouter>
    </QueryClientProvider>
  );
}
