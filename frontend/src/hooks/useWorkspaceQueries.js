import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { fetchAlerts, fetchSupportActions } from '../api/overview.js';
import {
  invalidateAfterAlertDecision,
  invalidateAfterSupportActionSync,
  queryKeys,
} from '../api/queryClient.js';
import {
  approveAlertRequest,
  dismissAlertRequest,
  fetchAlertActivity,
  fetchAlertDetail,
  fetchStudentDetail,
  fetchSupportActionDetail,
  patchRecommendationRequest,
  retrySupportActionRequest,
  syncSupportActionRequest,
} from '../api/workspace.js';

export function useWorkspaceAlertsQuery(params, { enabled = true } = {}) {
  return useQuery({
    queryKey: queryKeys.alertsList(params),
    queryFn: ({ signal }) => fetchAlerts(params, { signal }),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useWorkspaceSupportActionsQuery(params = { limit: 200, offset: 0 }, { enabled = true } = {}) {
  return useQuery({
    queryKey: queryKeys.supportActionsList(params),
    queryFn: ({ signal }) => fetchSupportActions(params, { signal }),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useAlertDetailQuery(alertId, { enabled = true } = {}) {
  return useQuery({
    queryKey: queryKeys.alertDetail(alertId),
    queryFn: ({ signal }) => fetchAlertDetail(alertId, { signal }),
    enabled: Boolean(alertId) && enabled,
  });
}

export function useAlertActivityQuery(alertId, params = { limit: 25, offset: 0 }, { enabled = true } = {}) {
  return useQuery({
    queryKey: queryKeys.alertActivity(alertId, params),
    queryFn: ({ signal }) => fetchAlertActivity(alertId, params, { signal }),
    enabled: Boolean(alertId) && enabled,
  });
}

export function useStudentDetailQuery(studentId, { enabled = true } = {}) {
  return useQuery({
    queryKey: queryKeys.studentDetail(studentId),
    queryFn: ({ signal }) => fetchStudentDetail(studentId, { signal }),
    enabled: Boolean(studentId) && enabled,
  });
}

export function useSupportActionDetailQuery(actionId, { enabled = true } = {}) {
  return useQuery({
    queryKey: queryKeys.supportActionDetail(actionId),
    queryFn: ({ signal }) => fetchSupportActionDetail(actionId, { signal }),
    enabled: Boolean(actionId) && enabled,
  });
}

export function useUpdateRecommendationMutation(alertId) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload) => patchRecommendationRequest(alertId, payload),
    onSuccess: async (updatedRecommendation) => {
      queryClient.setQueryData(queryKeys.alertDetail(alertId), (prev) => {
        if (!prev) return prev;
        return {
          ...prev,
          operational_priority:
            updatedRecommendation?.operational_priority || prev.operational_priority,
          recommendation: updatedRecommendation,
        };
      });
      await invalidateAfterAlertDecision(alertId);
    },
  });
}

export function useApproveAlertMutation(alertId) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload) => approveAlertRequest(alertId, payload),
    onSuccess: async (approveResponse) => {
      if (approveResponse?.alert) {
        queryClient.setQueryData(queryKeys.alertDetail(alertId), approveResponse.alert);
      }
      if (approveResponse?.support_action?.id) {
        queryClient.setQueryData(
          queryKeys.supportActionDetail(approveResponse.support_action.id),
          approveResponse.support_action,
        );
      }
      await invalidateAfterAlertDecision(alertId);
    },
  });
}

export function useDismissAlertMutation(alertId) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload) => dismissAlertRequest(alertId, payload),
    onSuccess: async (updatedAlert) => {
      if (updatedAlert) {
        queryClient.setQueryData(queryKeys.alertDetail(alertId), updatedAlert);
      }
      await invalidateAfterAlertDecision(alertId);
    },
  });
}

export function useSyncSupportActionMutation(actionId, alertId = null) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload) => syncSupportActionRequest(actionId, payload),
    onSuccess: async (updatedAction) => {
      if (updatedAction) {
        queryClient.setQueryData(queryKeys.supportActionDetail(actionId), updatedAction);
      }
      await invalidateAfterSupportActionSync(actionId, alertId);
    },
  });
}

export function useRetrySupportActionMutation(actionId, alertId = null) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => retrySupportActionRequest(actionId),
    onSuccess: async (updatedAction) => {
      if (updatedAction) {
        queryClient.setQueryData(queryKeys.supportActionDetail(actionId), updatedAction);
      }
      await invalidateAfterSupportActionSync(actionId, alertId);
    },
  });
}
