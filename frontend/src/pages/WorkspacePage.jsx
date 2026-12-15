import { useCallback, useEffect, useMemo, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useSearchParams } from 'react-router-dom';
import { RefreshCw } from 'lucide-react';
import RecordDetail from '../components/workspace/RecordDetail.jsx';
import WorkspaceQueue from '../components/workspace/WorkspaceQueue.jsx';
import { queryKeys } from '../api/queryClient.js';
import {
  useAlertDetailQuery,
  useSupportActionDetailQuery,
  useWorkspaceAlertsQuery,
  useWorkspaceSupportActionsQuery,
} from '../hooks/useWorkspaceQueries.js';
import { useDashboardQuery } from '../hooks/useOverviewQueries.js';
import { isClosedActionStatus } from '../utils/constants.js';
import { formatDateTime } from '../utils/format.js';
import './WorkspacePage.css';

const PAGE_SIZE = 15;
const VALID_TABS = new Set(['pending', 'active', 'closed']);

function resolveInitialTab(rawTab) {
  if (VALID_TABS.has(rawTab)) return rawTab;
  if (rawTab === 'actions') return 'active';
  return 'pending';
}

export default function WorkspacePage() {
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();

  const rawTab = searchParams.get('tab');
  const selectedAlertId = searchParams.get('alert') || null;
  const selectedActionId = searchParams.get('action') || null;

  const activeTab = resolveInitialTab(rawTab);

  const [filters, setFilters] = useState({
    search: '',
    priority: '',
    department: '',
  });
  const [closedKind, setClosedKind] = useState('all'); // 'all' | 'actions' | 'dismissed'
  const [page, setPage] = useState(0);

  const handleFiltersChange = useCallback(
    (nextFilters) => {
      setFilters(nextFilters);
      setPage(0);
      if (selectedAlertId || selectedActionId) {
        const next = new URLSearchParams();
        next.set('tab', activeTab);
        setSearchParams(next, { replace: true });
      }
    },
    [activeTab, selectedAlertId, selectedActionId, setSearchParams],
  );

  const handleClosedKindChange = useCallback(
    (nextKind) => {
      setClosedKind(nextKind);
      setPage(0);
      if (selectedAlertId || selectedActionId) {
        const next = new URLSearchParams();
        next.set('tab', activeTab);
        setSearchParams(next, { replace: true });
      }
    },
    [activeTab, selectedAlertId, selectedActionId, setSearchParams],
  );

  const commonSearch = filters.search || undefined;
  const commonPriority = filters.priority || undefined;
  const commonDept = filters.department || undefined;

  const pendingParams = useMemo(
    () => ({
      status: 'pending_coordinator_review',
      priority: commonPriority,
      department: commonDept,
      search: commonSearch,
      sort_by: 'operational_priority',
      sort_order: 'desc',
      limit: PAGE_SIZE,
      offset: activeTab === 'pending' ? page * PAGE_SIZE : 0,
    }),
    [activeTab, commonPriority, commonDept, commonSearch, page],
  );

  const activeActionsParams = useMemo(
    () => ({
      queue: 'active',
      priority: commonPriority,
      department: commonDept,
      search: commonSearch,
      limit: PAGE_SIZE,
      offset: activeTab === 'active' ? page * PAGE_SIZE : 0,
    }),
    [activeTab, commonPriority, commonDept, commonSearch, page],
  );

  const closedActionsLimit = closedKind === 'all' ? 50 : PAGE_SIZE;
  const closedActionsParams = useMemo(
    () => ({
      queue: 'closed',
      priority: commonPriority,
      department: commonDept,
      search: commonSearch,
      limit: closedActionsLimit,
      offset: activeTab === 'closed' && closedKind === 'actions' ? page * PAGE_SIZE : 0,
    }),
    [activeTab, closedKind, closedActionsLimit, commonPriority, commonDept, commonSearch, page],
  );

  const dismissedLimit = closedKind === 'all' ? 50 : PAGE_SIZE;
  const dismissedParams = useMemo(
    () => ({
      status: 'dismissed',
      priority: commonPriority,
      department: commonDept,
      search: commonSearch,
      sort_by: 'updated_at',
      sort_order: 'desc',
      limit: dismissedLimit,
      offset: activeTab === 'closed' && closedKind === 'dismissed' ? page * PAGE_SIZE : 0,
    }),
    [activeTab, closedKind, dismissedLimit, commonPriority, commonDept, commonSearch, page],
  );

  const pendingQuery = useWorkspaceAlertsQuery(pendingParams);
  const activeActionsQuery = useWorkspaceSupportActionsQuery(activeActionsParams);
  const closedActionsQuery = useWorkspaceSupportActionsQuery(closedActionsParams);
  const dismissedQuery = useWorkspaceAlertsQuery(dismissedParams);
  const dashboardQuery = useDashboardQuery();

  const needsDeepLinkTabResolution = Boolean(
    (!rawTab || rawTab === 'actions') && (selectedActionId || selectedAlertId),
  );

  // Inspect selected record only when deep-linked without an explicit workspace tab
  const deepLinkedActionQuery = useSupportActionDetailQuery(selectedActionId, {
    enabled: Boolean(selectedActionId) && needsDeepLinkTabResolution,
  });
  const deepLinkedAlertQuery = useAlertDetailQuery(selectedAlertId, {
    enabled: Boolean(selectedAlertId) && !selectedActionId && needsDeepLinkTabResolution,
  });

  // Auto-resolve tab ONLY on initial deep link (?alert=... or ?tab=actions&action=...)
  useEffect(() => {
    if (!needsDeepLinkTabResolution) return;

    if (selectedActionId && deepLinkedActionQuery.data) {
      const targetTab = isClosedActionStatus(deepLinkedActionQuery.data.status)
        ? 'closed'
        : 'active';
      const next = new URLSearchParams(searchParams);
      next.set('tab', targetTab);
      setSearchParams(next, { replace: true });
      return;
    }

    if (selectedAlertId && deepLinkedAlertQuery.data) {
      const al = deepLinkedAlertQuery.data;
      let targetTab = 'pending';
      if (al.human_review_status === 'dismissed' || al.human_review_status === 'superseded') {
        targetTab = 'closed';
      } else if (al.human_review_status === 'approved') {
        targetTab = isClosedActionStatus(al.support_action?.status) ? 'closed' : 'active';
      }
      const next = new URLSearchParams(searchParams);
      next.set('tab', targetTab);
      if (al.support_action?.id && !next.get('action')) {
        next.set('action', al.support_action.id);
      }
      setSearchParams(next, { replace: true });
    }
  }, [
    needsDeepLinkTabResolution,
    selectedActionId,
    selectedAlertId,
    deepLinkedActionQuery.data,
    deepLinkedAlertQuery.data,
    searchParams,
    setSearchParams,
  ]);

  const handleTabChange = useCallback(
    (nextTab) => {
      setPage(0);
      const next = new URLSearchParams();
      next.set('tab', nextTab);
      setSearchParams(next);
    },
    [setSearchParams],
  );

  const handleSelectAlert = useCallback(
    (alert) => {
      const next = new URLSearchParams();
      next.set('tab', activeTab);
      next.set('alert', alert.id);
      setSearchParams(next);
    },
    [activeTab, setSearchParams],
  );

  const handleSelectAction = useCallback(
    (action) => {
      const next = new URLSearchParams();
      next.set('tab', activeTab);
      next.set('action', action.id);
      if (action.alert_id) next.set('alert', action.alert_id);
      setSearchParams(next);
    },
    [activeTab, setSearchParams],
  );

  const handleClearSelection = useCallback(() => {
    const next = new URLSearchParams();
    next.set('tab', activeTab);
    setSearchParams(next);
  }, [activeTab, setSearchParams]);

  const handleAfterDecision = useCallback(
    (decisionType, payload) => {
      const next = new URLSearchParams();
      if (decisionType === 'approved' && payload?.alert?.id) {
        const targetTab = isClosedActionStatus(payload?.support_action?.status)
          ? 'closed'
          : 'active';
        next.set('tab', targetTab);
        next.set('alert', payload.alert.id);
        if (payload.support_action?.id) {
          next.set('action', payload.support_action.id);
        }
        setSearchParams(next, { replace: true });
      } else if (decisionType === 'dismissed' && payload?.id) {
        next.set('tab', 'closed');
        next.set('alert', payload.id);
        setSearchParams(next, { replace: true });
      }
    },
    [setSearchParams],
  );

  const handleRefreshWorkspace = () => {
    queryClient.invalidateQueries({ queryKey: queryKeys.alerts() });
    queryClient.invalidateQueries({ queryKey: queryKeys.supportActions() });
    queryClient.invalidateQueries({ queryKey: queryKeys.dashboard() });
    if (selectedAlertId) {
      queryClient.invalidateQueries({ queryKey: queryKeys.alertDetail(selectedAlertId) });
      queryClient.invalidateQueries({
        queryKey: ['sentio', 'alerts', 'activity', selectedAlertId],
      });
    }
    if (selectedActionId) {
      queryClient.invalidateQueries({ queryKey: queryKeys.supportActionDetail(selectedActionId) });
    }
  };

  const isRefreshing =
    pendingQuery.isFetching ||
    activeActionsQuery.isFetching ||
    closedActionsQuery.isFetching ||
    dismissedQuery.isFetching;

  const lastUpdatedIso = useMemo(() => {
    const latestMs = Math.max(
      pendingQuery.dataUpdatedAt || 0,
      activeActionsQuery.dataUpdatedAt || 0,
      closedActionsQuery.dataUpdatedAt || 0,
      dismissedQuery.dataUpdatedAt || 0,
    );
    return latestMs > 0 ? new Date(latestMs).toISOString() : null;
  }, [
    pendingQuery.dataUpdatedAt,
    activeActionsQuery.dataUpdatedAt,
    closedActionsQuery.dataUpdatedAt,
    dismissedQuery.dataUpdatedAt,
  ]);

  const hasSelection = Boolean(selectedAlertId || selectedActionId);

  return (
    <div className="workspace-page">
      <header className="workspace-topbar">
        <div>
          <h1 className="workspace-title">Workspace</h1>
          <p className="workspace-subtitle">
            See who needs support, understand what prompted outreach, and coordinate departmental
            assistance.
          </p>
        </div>

        <div className="workspace-topbar-actions">
          <span className="last-updated-text">
            {lastUpdatedIso
              ? isRefreshing
                ? `Last updated ${formatDateTime(lastUpdatedIso)} · Refreshing…`
                : `Last updated ${formatDateTime(lastUpdatedIso)}`
              : isRefreshing
                ? 'Loading queue…'
                : 'Not yet refreshed'}
          </span>
          <button
            type="button"
            className="btn btn-secondary"
            disabled={isRefreshing}
            onClick={handleRefreshWorkspace}
          >
            <RefreshCw size={15} aria-hidden="true" />
            <span>{isRefreshing ? 'Refreshing…' : 'Refresh'}</span>
          </button>
        </div>
      </header>

      <div className={`workspace-split ${hasSelection ? 'workspace-has-selection' : ''}`}>
        <WorkspaceQueue
          activeTab={activeTab}
          onTabChange={handleTabChange}
          filters={filters}
          onFiltersChange={handleFiltersChange}
          closedKind={closedKind}
          onClosedKindChange={handleClosedKindChange}
          page={page}
          pageSize={PAGE_SIZE}
          onPageChange={setPage}
          selectedAlertId={selectedAlertId}
          selectedActionId={selectedActionId}
          onSelectAlert={handleSelectAlert}
          onSelectAction={handleSelectAction}
          pendingQuery={pendingQuery}
          activeActionsQuery={activeActionsQuery}
          closedActionsQuery={closedActionsQuery}
          dismissedQuery={dismissedQuery}
          dashboardTotals={dashboardQuery.data || null}
        />

        <RecordDetail
          selectedAlertId={selectedAlertId}
          selectedActionId={selectedActionId}
          onClearSelection={handleClearSelection}
          onAfterDecision={handleAfterDecision}
        />
      </div>
    </div>
  );
}
