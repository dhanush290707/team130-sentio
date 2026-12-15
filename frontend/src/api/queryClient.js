import { QueryClient } from '@tanstack/react-query';

export const OVERVIEW_STALE_TIME_MS = 60 * 1000; // 60 seconds
export const OVERVIEW_GC_TIME_MS = 10 * 60 * 1000; // 10 minutes

export const queryKeys = {
  all: ['sentio'],
  dashboard: () => ['sentio', 'dashboard'],
  alerts: () => ['sentio', 'alerts'],
  alertsList: (params = {}) => ['sentio', 'alerts', 'list', params],
  alertDetail: (alertId) => ['sentio', 'alerts', 'detail', alertId],
  alertActivity: (alertId, params = {}) => ['sentio', 'alerts', 'activity', alertId, params],
  supportActions: () => ['sentio', 'support-actions'],
  supportActionsList: (params = {}) => ['sentio', 'support-actions', 'list', params],
  supportActionDetail: (actionId) => ['sentio', 'support-actions', 'detail', actionId],
  students: () => ['sentio', 'students'],
  studentDetail: (studentId) => ['sentio', 'students', 'detail', studentId],
  impact: () => ['sentio', 'impact'],
};

function shouldRetryQuery(failureCount, error) {
  if (!error) return false;
  // Never automatically retry authentication failures, client errors, or timeouts
  if (error.isTimeout) return false;
  if (error.status === 401 || error.status === 403 || error.status === 429) return false;
  if (error.status >= 400 && error.status < 500) return false;
  return failureCount < 1;
}

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: OVERVIEW_STALE_TIME_MS,
      gcTime: OVERVIEW_GC_TIME_MS,
      refetchOnWindowFocus: false,
      retry: shouldRetryQuery,
    },
    mutations: {
      // Never automatically retry state-changing requests or auth mutations
      retry: false,
    },
  },
});

/**
 * Cancel all outstanding authenticated queries and clear in-memory caches.
 * Called on logout, session expiration (401), and account switches.
 */
export async function clearAuthenticatedCache() {
  await queryClient.cancelQueries();
  queryClient.clear();
}

export function invalidateOverviewQueries() {
  return Promise.all([
    queryClient.invalidateQueries({ queryKey: queryKeys.dashboard() }),
    queryClient.invalidateQueries({ queryKey: queryKeys.alerts() }),
    queryClient.invalidateQueries({ queryKey: queryKeys.supportActions() }),
  ]);
}

export function invalidateInsightsQueries() {
  return Promise.all([
    queryClient.invalidateQueries({ queryKey: queryKeys.dashboard() }),
    queryClient.invalidateQueries({ queryKey: queryKeys.impact() }),
  ]);
}

/**
 * Reusable invalidation pattern for future Phase 3 Workspace alert decisions
 * (approve, dismiss, or recommendation update).
 */
export function invalidateAfterAlertDecision(alertId) {
  const tasks = [
    queryClient.invalidateQueries({ queryKey: queryKeys.dashboard() }),
    queryClient.invalidateQueries({ queryKey: queryKeys.alerts() }),
    queryClient.invalidateQueries({ queryKey: queryKeys.supportActions() }),
    queryClient.invalidateQueries({ queryKey: queryKeys.impact() }),
  ];
  if (alertId) {
    tasks.push(queryClient.invalidateQueries({ queryKey: queryKeys.alertDetail(alertId) }));
    tasks.push(
      queryClient.invalidateQueries({ queryKey: ['sentio', 'alerts', 'activity', alertId] }),
    );
  }
  return Promise.all(tasks);
}

/**
 * Reusable invalidation pattern for future Phase 3 ServiceNow task sync or retry.
 */
export function invalidateAfterSupportActionSync(actionId, alertId = null) {
  const tasks = [
    queryClient.invalidateQueries({ queryKey: queryKeys.supportActions() }),
    queryClient.invalidateQueries({ queryKey: queryKeys.dashboard() }),
    queryClient.invalidateQueries({ queryKey: queryKeys.impact() }),
  ];
  if (actionId) {
    tasks.push(queryClient.invalidateQueries({ queryKey: queryKeys.supportActionDetail(actionId) }));
  }
  if (alertId) {
    tasks.push(queryClient.invalidateQueries({ queryKey: queryKeys.alertDetail(alertId) }));
    tasks.push(
      queryClient.invalidateQueries({ queryKey: ['sentio', 'alerts', 'activity', alertId] }),
    );
  }
  return Promise.all(tasks);
}
