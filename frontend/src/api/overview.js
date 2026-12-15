import { apiRequest } from './client.js';

export const DEFAULT_PENDING_ALERTS_PARAMS = {
  status: 'pending_coordinator_review',
  limit: 5,
  offset: 0,
  sort_by: 'operational_priority',
  sort_order: 'desc',
};

export const DEFAULT_SUPPORT_ACTIONS_PARAMS = {
  limit: 50,
  offset: 0,
};

export function fetchDashboard({ signal } = {}) {
  return apiRequest('/api/dashboard', { signal });
}

export function fetchAlerts(params = {}, { signal } = {}) {
  const merged = { ...DEFAULT_PENDING_ALERTS_PARAMS, ...params };
  const qs = new URLSearchParams();

  if (merged.status) qs.set('status', merged.status);
  if (merged.priority) qs.set('priority', merged.priority);
  if (merged.department) qs.set('department', merged.department);
  if (merged.search) qs.set('search', merged.search);
  if (merged.sort_by) qs.set('sort_by', merged.sort_by);
  if (merged.sort_order) qs.set('sort_order', merged.sort_order);
  if (merged.limit !== undefined && merged.limit !== null) {
    qs.set('limit', String(merged.limit));
  }
  if (merged.offset !== undefined && merged.offset !== null) {
    qs.set('offset', String(merged.offset));
  }

  const query = qs.toString();
  return apiRequest(query ? `/api/alerts?${query}` : '/api/alerts', { signal });
}

export function fetchSupportActions(params = {}, { signal } = {}) {
  const merged = { ...DEFAULT_SUPPORT_ACTIONS_PARAMS, ...params };
  const qs = new URLSearchParams();

  if (merged.status) qs.set('status', merged.status);
  if (merged.queue) qs.set('queue', merged.queue);
  if (merged.priority) qs.set('priority', merged.priority);
  if (merged.department) qs.set('department', merged.department);
  if (merged.search) qs.set('search', merged.search);
  if (merged.limit !== undefined && merged.limit !== null) {
    qs.set('limit', String(merged.limit));
  }
  if (merged.offset !== undefined && merged.offset !== null) {
    qs.set('offset', String(merged.offset));
  }

  const query = qs.toString();
  return apiRequest(query ? `/api/support-actions?${query}` : '/api/support-actions', { signal });
}
