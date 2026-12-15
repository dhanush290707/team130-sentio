import { apiRequest } from './client.js';

export function fetchAlertDetail(alertId, { signal } = {}) {
  return apiRequest(`/api/alerts/${encodeURIComponent(alertId)}`, { signal });
}

export function fetchAlertActivity(alertId, { limit = 25, offset = 0 } = {}, { signal } = {}) {
  const qs = new URLSearchParams({
    limit: String(limit),
    offset: String(offset),
  });
  return apiRequest(
    `/api/alerts/${encodeURIComponent(alertId)}/activity?${qs.toString()}`,
    { signal },
  );
}

export function fetchStudentDetail(studentId, { signal } = {}) {
  return apiRequest(`/api/students/${encodeURIComponent(studentId)}`, { signal });
}

export function fetchSupportActionDetail(actionId, { signal } = {}) {
  return apiRequest(`/api/support-actions/${encodeURIComponent(actionId)}`, { signal });
}

export function patchRecommendationRequest(alertId, payload) {
  return apiRequest(`/api/alerts/${encodeURIComponent(alertId)}/recommendation`, {
    method: 'PATCH',
    body: payload,
  });
}

export function approveAlertRequest(alertId, payload = {}) {
  return apiRequest(`/api/alerts/${encodeURIComponent(alertId)}/approve`, {
    method: 'POST',
    body: payload,
  });
}

export function dismissAlertRequest(alertId, payload) {
  return apiRequest(`/api/alerts/${encodeURIComponent(alertId)}/dismiss`, {
    method: 'POST',
    body: payload,
  });
}

export function syncSupportActionRequest(actionId, payload = {}) {
  return apiRequest(`/api/support-actions/${encodeURIComponent(actionId)}/sync`, {
    method: 'POST',
    body: payload,
  });
}

export function retrySupportActionRequest(actionId) {
  return apiRequest(`/api/support-actions/${encodeURIComponent(actionId)}/retry`, {
    method: 'POST',
  });
}
