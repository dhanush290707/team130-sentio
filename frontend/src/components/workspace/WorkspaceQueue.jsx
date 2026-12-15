import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import {
  ChevronLeft,
  ChevronRight,
  RotateCcw,
  Search,
  X,
} from 'lucide-react';
import {
  ACADEMIC_DEPARTMENTS,
  PRIORITY_OPTIONS,
  SUPPORT_DEPARTMENTS,
} from '../../utils/constants.js';
import { formatApiError } from '../../utils/errors.js';
import {
  formatDateTime,
  formatIssueTitle,
  formatObservationSummary,
  formatRelativeTime,
  getSignalSourceInfo,
  getStudentInitials,
  getSupportActionSourceInfo,
} from '../../utils/format.js';

const QUEUE_TABS = [
  { id: 'pending', label: 'Pending' },
  { id: 'active', label: 'Active' },
  { id: 'closed', label: 'Closed' },
];

export default function WorkspaceQueue({
  activeTab,
  onTabChange,
  filters,
  onFiltersChange,
  closedKind,
  onClosedKindChange,
  page,
  pageSize,
  onPageChange,
  selectedAlertId,
  selectedActionId,
  onSelectAlert,
  onSelectAction,
  pendingQuery,
  activeActionsQuery,
  closedActionsQuery,
  dismissedQuery,
  dashboardTotals,
}) {
  const [searchDraft, setSearchDraft] = useState(filters.search || '');
  const tabRefs = useRef([]);
  const searchInputId = useId();
  const prioritySelectId = useId();
  const deptSelectId = useId();

  useEffect(() => {
    setSearchDraft(filters.search || '');
  }, [filters.search]);

  // Debounce server-side search across all queue tabs
  useEffect(() => {
    const trimmed = searchDraft.trim();
    if (trimmed === (filters.search || '')) return undefined;
    const handle = window.setTimeout(() => {
      onFiltersChange({ ...filters, search: trimmed });
    }, 280);
    return () => window.clearTimeout(handle);
  }, [searchDraft, filters, onFiltersChange]);

  const handleTabKeyDown = useCallback(
    (e, currentIndex) => {
      let nextIndex = null;
      if (e.key === 'ArrowRight') nextIndex = (currentIndex + 1) % QUEUE_TABS.length;
      else if (e.key === 'ArrowLeft')
        nextIndex = (currentIndex - 1 + QUEUE_TABS.length) % QUEUE_TABS.length;
      else if (e.key === 'Home') nextIndex = 0;
      else if (e.key === 'End') nextIndex = QUEUE_TABS.length - 1;

      if (nextIndex !== null) {
        e.preventDefault();
        const targetTab = QUEUE_TABS[nextIndex];
        tabRefs.current[nextIndex]?.focus();
        onTabChange(targetTab.id);
      }
    },
    [onTabChange],
  );

  const closedActionsTotal = closedActionsQuery.data?.total ?? 0;
  const dismissedTotal = dismissedQuery.data?.total ?? 0;

  const hasActiveFilters = Boolean(filters.search || filters.priority || filters.department);
  const unfilteredClosedCacheRef = useRef(null);
  if (!hasActiveFilters && closedActionsQuery.data && dismissedQuery.data) {
    unfilteredClosedCacheRef.current = closedActionsTotal + dismissedTotal;
  }

  const filteredTabCounts = {
    pending: pendingQuery.data?.total ?? null,
    active: activeActionsQuery.data?.total ?? null,
    closed:
      closedActionsQuery.data && dismissedQuery.data
        ? closedActionsTotal + dismissedTotal
        : null,
  };

  const totalTabCounts = useMemo(() => {
    if (!hasActiveFilters) return filteredTabCounts;
    const closedFallback =
      unfilteredClosedCacheRef.current ??
      (dashboardTotals
        ? (dashboardTotals.completed_support_actions || 0) + (dashboardTotals.dismissed_alerts || 0)
        : null);
    return {
      pending: dashboardTotals?.pending_reviews ?? filteredTabCounts.pending,
      active: dashboardTotals?.active_support_actions ?? filteredTabCounts.active,
      closed: closedFallback,
    };
  }, [hasActiveFilters, filteredTabCounts, dashboardTotals]);

  const tabCounts = hasActiveFilters ? filteredTabCounts : totalTabCounts;

  const combinedClosedItems = useMemo(() => {
    if (closedKind !== 'all') return [];
    const list = [];
    for (const act of closedActionsQuery.data?.items || []) {
      list.push({
        kind: 'action',
        key: `action-${act.id}`,
        timestamp: act.updated_at || act.created_at,
        item: act,
      });
    }
    for (const al of dismissedQuery.data?.items || []) {
      list.push({
        kind: 'dismissed_alert',
        key: `alert-${al.id}`,
        timestamp: al.updated_at || al.created_at,
        item: al,
      });
    }
    return list.sort((a, b) => new Date(b.timestamp).getTime() - new Date(a.timestamp).getTime());
  }, [closedKind, closedActionsQuery.data, dismissedQuery.data]);

  const isClosedAllMode = activeTab === 'closed' && closedKind === 'all';
  const combinedNeedsNarrowing =
    isClosedAllMode &&
    ((closedActionsQuery.data?.total ?? 0) > (closedActionsQuery.data?.items?.length ?? 0) ||
      (dismissedQuery.data?.total ?? 0) > (dismissedQuery.data?.items?.length ?? 0));

  const currentTotalForFooter =
    activeTab === 'pending'
      ? pendingQuery.data?.total ?? 0
      : activeTab === 'active'
        ? activeActionsQuery.data?.total ?? 0
        : closedKind === 'actions'
          ? closedActionsTotal
          : closedKind === 'dismissed'
            ? dismissedTotal
            : closedActionsTotal + dismissedTotal;

  const totalPages = Math.max(1, Math.ceil(currentTotalForFooter / pageSize));
  const departmentChoices =
    activeTab === 'active' || (activeTab === 'closed' && closedKind === 'actions')
      ? SUPPORT_DEPARTMENTS
      : activeTab === 'pending' || (activeTab === 'closed' && closedKind === 'dismissed')
        ? ACADEMIC_DEPARTMENTS
        : Array.from(new Set([...SUPPORT_DEPARTMENTS, ...ACADEMIC_DEPARTMENTS]));

  const clearFilters = () => {
    setSearchDraft('');
    onFiltersChange({ search: '', priority: '', department: '' });
  };

  return (
    <aside className="card workspace-queue-panel" aria-label="Record queue">
      <div className="queue-header">
        <div className="queue-tabs" role="tablist" aria-label="Workspace record queues">
          {QUEUE_TABS.map((tab, idx) => {
            const isSelected = activeTab === tab.id;
            const countVal = tabCounts[tab.id];
            return (
              <button
                key={tab.id}
                ref={(el) => {
                  tabRefs.current[idx] = el;
                }}
                id={`workspace-tab-${tab.id}`}
                type="button"
                role="tab"
                aria-selected={isSelected}
                tabIndex={isSelected ? 0 : -1}
                className="queue-tab"
                onClick={() => onTabChange(tab.id)}
                onKeyDown={(e) => handleTabKeyDown(e, idx)}
              >
                <span>{tab.label}</span>
                {countVal !== null && (
                  <span
                    className={`queue-tab-count ${hasActiveFilters ? 'queue-tab-count-filtered' : ''}`}
                    title={
                      hasActiveFilters && totalTabCounts[tab.id] !== null
                        ? `${countVal} matching of ${totalTabCounts[tab.id]} total in ${tab.label}`
                        : `${countVal} total in ${tab.label}`
                    }
                    aria-label={
                      hasActiveFilters && totalTabCounts[tab.id] !== null
                        ? `${countVal} matching of ${totalTabCounts[tab.id]} total records`
                        : `${countVal} total records`
                    }
                  >
                    {hasActiveFilters && totalTabCounts[tab.id] !== null
                      ? `${countVal}/${totalTabCounts[tab.id]}`
                      : countVal}
                  </span>
                )}
              </button>
            );
          })}
        </div>

        <div className="queue-filters">
          <div className="queue-search-wrap">
            <label htmlFor={searchInputId} className="visually-hidden">
              Search queue records by student name, ID, department, or ServiceNow task number
            </label>
            <Search size={15} className="queue-search-icon" aria-hidden="true" />
            <input
              id={searchInputId}
              type="search"
              className="queue-search-input"
              placeholder="Search by student name, ID, department, or task number…"
              value={searchDraft}
              onChange={(e) => setSearchDraft(e.target.value)}
            />
            {searchDraft && (
              <button
                type="button"
                className="queue-clear-btn"
                aria-label="Clear search"
                onClick={() => {
                  setSearchDraft('');
                  onFiltersChange({ ...filters, search: '' });
                }}
              >
                <X size={14} aria-hidden="true" />
              </button>
            )}
          </div>

          <div className={`queue-select-row ${hasActiveFilters ? 'queue-select-row-filtered' : ''}`}>
            <div className="queue-select-group">
              <label htmlFor={prioritySelectId} className="visually-hidden">
                Filter by operational priority
              </label>
              <select
                id={prioritySelectId}
                className="queue-select"
                value={filters.priority}
                onChange={(e) => onFiltersChange({ ...filters, priority: e.target.value })}
              >
                <option value="">All priorities</option>
                {PRIORITY_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="queue-select-group">
              <label htmlFor={deptSelectId} className="visually-hidden">
                Filter by department
              </label>
              <select
                id={deptSelectId}
                className="queue-select"
                value={filters.department}
                onChange={(e) => onFiltersChange({ ...filters, department: e.target.value })}
              >
                <option value="">All departments</option>
                {departmentChoices.map((dept) => (
                  <option key={dept} value={dept}>
                    {dept}
                  </option>
                ))}
              </select>
            </div>

            {hasActiveFilters && (
              <button
                type="button"
                className="queue-reset-icon-btn"
                title="Reset search and filters"
                aria-label="Reset search and filters"
                onClick={clearFilters}
              >
                <RotateCcw size={15} aria-hidden="true" />
              </button>
            )}
          </div>

          {activeTab === 'closed' && (
            <div className="queue-closed-kind-row" role="group" aria-label="Filter closed record type">
              {[
                { id: 'all', label: `All (${closedActionsTotal + dismissedTotal})` },
                { id: 'actions', label: `Completed actions (${closedActionsTotal})` },
                { id: 'dismissed', label: `Dismissed alerts (${dismissedTotal})` },
              ].map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  className={`kind-chip ${closedKind === opt.id ? 'kind-chip-active' : ''}`}
                  onClick={() => onClosedKindChange(opt.id)}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          )}

          {combinedNeedsNarrowing && (
            <p className="queue-scope-note">
              Showing up to 50 recent records from completed referrals and closed reviews. Select a
              category above to browse all pages.
            </p>
          )}
        </div>
      </div>

      <div
        className="queue-scroll-area"
        role="tabpanel"
        aria-labelledby={`workspace-tab-${activeTab}`}
      >
        {activeTab === 'pending' && (
          <AlertsList
            query={pendingQuery}
            selectedAlertId={selectedAlertId}
            onSelectAlert={onSelectAlert}
            hasActiveFilters={hasActiveFilters}
            onClearFilters={clearFilters}
            emptyMessage="No students are currently awaiting coordinator review."
            kind="pending"
          />
        )}

        {activeTab === 'active' && (
          <ActionsList
            query={activeActionsQuery}
            selectedActionId={selectedActionId}
            selectedAlertId={selectedAlertId}
            onSelectAction={onSelectAction}
            hasActiveFilters={hasActiveFilters}
            onClearFilters={clearFilters}
            emptyMessage="No active support referrals are open right now."
            kind="active"
          />
        )}

        {activeTab === 'closed' && closedKind === 'actions' && (
          <ActionsList
            query={closedActionsQuery}
            selectedActionId={selectedActionId}
            selectedAlertId={selectedAlertId}
            onSelectAction={onSelectAction}
            hasActiveFilters={hasActiveFilters}
            onClearFilters={clearFilters}
            emptyMessage="No completed support referrals found."
            kind="completed"
          />
        )}

        {activeTab === 'closed' && closedKind === 'dismissed' && (
          <AlertsList
            query={dismissedQuery}
            selectedAlertId={selectedAlertId}
            onSelectAlert={onSelectAlert}
            hasActiveFilters={hasActiveFilters}
            onClearFilters={clearFilters}
            emptyMessage="No reviews closed without outreach."
            kind="dismissed"
          />
        )}

        {activeTab === 'closed' && closedKind === 'all' && (
          <ClosedCombinedList
            actionsQuery={closedActionsQuery}
            dismissedQuery={dismissedQuery}
            items={combinedClosedItems}
            selectedActionId={selectedActionId}
            selectedAlertId={selectedAlertId}
            onSelectAction={onSelectAction}
            onSelectAlert={onSelectAlert}
            hasActiveFilters={hasActiveFilters}
            onClearFilters={clearFilters}
          />
        )}
      </div>

      {!isClosedAllMode && (
        <div className="queue-footer">
          <span className="queue-footer-count">
            {currentTotalForFooter === 0
              ? hasActiveFilters && totalTabCounts[activeTab] !== null
                ? `0 matching (${totalTabCounts[activeTab]} total)`
                : '0 records'
              : `Showing ${page * pageSize + 1}–${Math.min(
                  (page + 1) * pageSize,
                  currentTotalForFooter,
                )} of ${currentTotalForFooter}${
                  hasActiveFilters && totalTabCounts[activeTab] !== null
                    ? ` (${totalTabCounts[activeTab]} total)`
                    : ''
                }`}
          </span>
          <div className="queue-pager">
            <button
              type="button"
              className="pager-btn"
              aria-label="Previous page"
              disabled={page === 0}
              onClick={() => onPageChange(Math.max(0, page - 1))}
            >
              <ChevronLeft size={14} aria-hidden="true" />
              <span>Prev</span>
            </button>
            <span className="pager-page-label">
              {page + 1} / {totalPages}
            </span>
            <button
              type="button"
              className="pager-btn"
              aria-label="Next page"
              disabled={page + 1 >= totalPages}
              onClick={() => onPageChange(page + 1)}
            >
              <span>Next</span>
              <ChevronRight size={14} aria-hidden="true" />
            </button>
          </div>
        </div>
      )}

      {isClosedAllMode && (
        <div className="queue-footer">
          <span className="queue-footer-count">
            {combinedClosedItems.length} loaded ({currentTotalForFooter} total matching)
          </span>
        </div>
      )}
    </aside>
  );
}

function AlertsList({
  query,
  selectedAlertId,
  onSelectAlert,
  hasActiveFilters,
  onClearFilters,
  emptyMessage,
  kind,
}) {
  if (query.isPending && !query.data) {
    return (
      <div className="queue-state" aria-busy="true">
        {Array.from({ length: 4 }).map((_, idx) => (
          <div key={idx} className="queue-skeleton-card">
            <div className="skeleton-line" style={{ width: '55%' }} />
            <div className="skeleton-line" style={{ width: '85%' }} />
            <div className="skeleton-line" style={{ width: '40%' }} />
          </div>
        ))}
      </div>
    );
  }

  if (query.isError && !query.data) {
    return (
      <div className="queue-state" role="alert">
        <p className="queue-state-text">
          Unable to load alerts: {formatApiError(query.error)}
        </p>
        <button type="button" className="btn btn-secondary" onClick={() => query.refetch()}>
          Retry
        </button>
      </div>
    );
  }

  const items = query.data?.items || [];
  if (items.length === 0) {
    return (
      <div className="queue-state">
        <p className="queue-state-text">
          {hasActiveFilters ? 'No alerts match the current filters.' : emptyMessage}
        </p>
        {hasActiveFilters && (
          <button type="button" className="btn btn-secondary" onClick={onClearFilters}>
            Clear filters
          </button>
        )}
      </div>
    );
  }

  return (
    <ul className="queue-card-list" role="list">
      {items.map((alert) => {
        const prio = (alert.operational_priority || 'low').toLowerCase();
        const isSelected = selectedAlertId === alert.id || selectedAlertId === alert.alert_code;
        const signalInfo = getSignalSourceInfo(alert.signal_source);
        return (
          <li key={alert.id}>
            <button
              type="button"
              className={`queue-card queue-card-${prio} ${isSelected ? 'queue-card-selected' : ''}`}
              aria-current={isSelected ? 'true' : undefined}
              onClick={() => onSelectAlert(alert)}
            >
              <div className="queue-card-top">
                <div className="queue-student-row">
                  <span className="queue-avatar" aria-hidden="true">
                    {getStudentInitials(alert.student_name)}
                  </span>
                  <div className="queue-student-meta">
                    <span className="queue-card-name">{alert.student_name}</span>
                    <span className="queue-card-sub">
                      {alert.student_id} · {alert.department} · {alert.alert_code}
                    </span>
                  </div>
                </div>
                {kind === 'dismissed' ? (
                  <span className="closed-kind-pill closed-kind-dismissed">Dismissed Alert</span>
                ) : (
                  <span className={`priority-badge priority-${prio}`}>{prio}</span>
                )}
              </div>

              <div className="queue-card-title">{formatIssueTitle(alert)}</div>
              <div className="queue-card-summary">
                {formatObservationSummary(alert.concise_summary)}
              </div>

              <div className="queue-card-bottom">
                <span className={`signal-pill signal-pill-${signalInfo.kind}`}>
                  {signalInfo.label}
                </span>
                <span
                  className="queue-card-time"
                  title={formatDateTime(
                    kind === 'dismissed' ? alert.updated_at : alert.created_at,
                  )}
                >
                  {formatRelativeTime(kind === 'dismissed' ? alert.updated_at : alert.created_at)}
                </span>
              </div>
            </button>
          </li>
        );
      })}
    </ul>
  );
}

function ActionsList({
  query,
  selectedActionId,
  selectedAlertId,
  onSelectAction,
  hasActiveFilters,
  onClearFilters,
  emptyMessage,
  kind,
}) {
  if (query.isPending && !query.data) {
    return (
      <div className="queue-state" aria-busy="true">
        {Array.from({ length: 4 }).map((_, idx) => (
          <div key={idx} className="queue-skeleton-card">
            <div className="skeleton-line" style={{ width: '60%' }} />
            <div className="skeleton-line" style={{ width: '90%' }} />
          </div>
        ))}
      </div>
    );
  }

  if (query.isError && !query.data) {
    return (
      <div className="queue-state" role="alert">
        <p className="queue-state-text">
          Unable to load support actions: {formatApiError(query.error)}
        </p>
        <button type="button" className="btn btn-secondary" onClick={() => query.refetch()}>
          Retry
        </button>
      </div>
    );
  }

  const items = query.data?.items || [];
  if (items.length === 0) {
    return (
      <div className="queue-state">
        <p className="queue-state-text">
          {hasActiveFilters ? 'No support actions match the current filters.' : emptyMessage}
        </p>
        {hasActiveFilters && (
          <button type="button" className="btn btn-secondary" onClick={onClearFilters}>
            Clear filters
          </button>
        )}
      </div>
    );
  }

  return (
    <ul className="queue-card-list" role="list">
      {items.map((action) => {
        const prio = (action.operational_priority || 'low').toLowerCase();
        const isSelected =
          selectedActionId === action.id ||
          (!selectedActionId && selectedAlertId === action.alert_id);
        const sourceInfo = getSupportActionSourceInfo(action);
        return (
          <li key={action.id}>
            <button
              type="button"
              className={`queue-card queue-card-${prio} ${isSelected ? 'queue-card-selected' : ''}`}
              aria-current={isSelected ? 'true' : undefined}
              onClick={() => onSelectAction(action)}
            >
              <div className="queue-card-top">
                <div className="queue-student-row">
                  <span className="queue-avatar" aria-hidden="true">
                    {getStudentInitials(action.student_name || action.student_id)}
                  </span>
                  <div className="queue-student-meta">
                    <span className="queue-card-name">
                      {action.student_name || action.student_id}
                    </span>
                    <span className="queue-card-sub">
                      {action.student_id} · {action.assigned_department}
                      {action.alert_code ? ` · ${action.alert_code}` : ''}
                    </span>
                  </div>
                </div>
                {kind === 'completed' ? (
                  <span className="closed-kind-pill closed-kind-completed">
                    Completed · {action.status}
                  </span>
                ) : (
                  <span
                    className={`action-status-pill action-status-${action.status.toLowerCase().replace(/\s+/g, '-')}`}
                  >
                    {action.status}
                  </span>
                )}
              </div>

              <div className="queue-card-summary">{action.short_description}</div>

              <div className="queue-card-bottom">
                <span
                  className={
                    sourceInfo.kind === 'historical_seed'
                      ? 'source-pill-seeded'
                      : 'source-pill-servicenow'
                  }
                >
                  {sourceInfo.label}
                </span>
                <span
                  className="queue-card-time"
                  title={formatDateTime(action.updated_at || action.created_at)}
                >
                  {formatRelativeTime(action.updated_at || action.created_at)}
                </span>
              </div>
            </button>
          </li>
        );
      })}
    </ul>
  );
}

function ClosedCombinedList({
  actionsQuery,
  dismissedQuery,
  items,
  selectedActionId,
  selectedAlertId,
  onSelectAction,
  onSelectAlert,
  hasActiveFilters,
  onClearFilters,
}) {
  const isInitialLoading =
    (actionsQuery.isPending && !actionsQuery.data) ||
    (dismissedQuery.isPending && !dismissedQuery.data);

  if (isInitialLoading) {
    return (
      <div className="queue-state" aria-busy="true">
        {Array.from({ length: 4 }).map((_, idx) => (
          <div key={idx} className="queue-skeleton-card">
            <div className="skeleton-line" style={{ width: '55%' }} />
            <div className="skeleton-line" style={{ width: '85%' }} />
          </div>
        ))}
      </div>
    );
  }

  if (
    actionsQuery.isError &&
    dismissedQuery.isError &&
    !actionsQuery.data &&
    !dismissedQuery.data
  ) {
    return (
      <div className="queue-state" role="alert">
        <p className="queue-state-text">
          Unable to load closed records:{' '}
          {formatApiError(actionsQuery.error || dismissedQuery.error)}
        </p>
        <button
          type="button"
          className="btn btn-secondary"
          onClick={() => {
            actionsQuery.refetch();
            dismissedQuery.refetch();
          }}
        >
          Retry
        </button>
      </div>
    );
  }

  if (items.length === 0) {
    return (
      <div className="queue-state">
        <p className="queue-state-text">
          {hasActiveFilters
            ? 'No closed records match the current filters.'
            : 'No closed alerts or completed support actions found.'}
        </p>
        {hasActiveFilters && (
          <button type="button" className="btn btn-secondary" onClick={onClearFilters}>
            Clear filters
          </button>
        )}
      </div>
    );
  }

  return (
    <ul className="queue-card-list" role="list">
      {items.map((entry) => {
        if (entry.kind === 'dismissed_alert') {
          const alert = entry.item;
          const prio = (alert.operational_priority || 'low').toLowerCase();
          const isSelected = selectedAlertId === alert.id || selectedAlertId === alert.alert_code;
          return (
            <li key={entry.key}>
              <button
                type="button"
                className={`queue-card queue-card-${prio} ${isSelected ? 'queue-card-selected' : ''}`}
                aria-current={isSelected ? 'true' : undefined}
                onClick={() => onSelectAlert(alert)}
              >
                <div className="queue-card-top">
                  <div className="queue-student-row">
                    <span className="queue-avatar" aria-hidden="true">
                      {getStudentInitials(alert.student_name)}
                    </span>
                    <div className="queue-student-meta">
                      <span className="queue-card-name">{alert.student_name}</span>
                      <span className="queue-card-sub">
                        {alert.student_id} · {alert.department} · {alert.alert_code}
                      </span>
                    </div>
                  </div>
                  <span className="closed-kind-pill closed-kind-dismissed">Dismissed Alert</span>
                </div>

                <div className="queue-card-title">{formatIssueTitle(alert)}</div>
                <div className="queue-card-summary">
                  {formatObservationSummary(alert.concise_summary)}
                </div>
                <div className="queue-card-bottom">
                  <span className="queue-card-sub">Closed alert record</span>
                  <span className="queue-card-time" title={formatDateTime(alert.updated_at)}>
                    {formatRelativeTime(alert.updated_at)}
                  </span>
                </div>
              </button>
            </li>
          );
        }

        const action = entry.item;
        const prio = (action.operational_priority || 'low').toLowerCase();
        const isSelected =
          selectedActionId === action.id ||
          (!selectedActionId && selectedAlertId === action.alert_id);
        const sourceInfo = getSupportActionSourceInfo(action);
        return (
          <li key={entry.key}>
            <button
              type="button"
              className={`queue-card queue-card-${prio} ${isSelected ? 'queue-card-selected' : ''}`}
              aria-current={isSelected ? 'true' : undefined}
              onClick={() => onSelectAction(action)}
            >
              <div className="queue-card-top">
                <div className="queue-student-row">
                  <span className="queue-avatar" aria-hidden="true">
                    {getStudentInitials(action.student_name || action.student_id)}
                  </span>
                  <div className="queue-student-meta">
                    <span className="queue-card-name">
                      {action.student_name || action.student_id}
                    </span>
                    <span className="queue-card-sub">
                      {action.student_id} · {action.assigned_department}
                      {action.alert_code ? ` · ${action.alert_code}` : ''}
                    </span>
                  </div>
                </div>
                <span className="closed-kind-pill closed-kind-completed">
                  Completed · {action.status}
                </span>
              </div>

              <div className="queue-card-summary">{action.short_description}</div>

              <div className="queue-card-bottom">
                <span
                  className={
                    sourceInfo.kind === 'historical_seed'
                      ? 'source-pill-seeded'
                      : 'source-pill-servicenow'
                  }
                >
                  {sourceInfo.label}
                </span>
                <span
                  className="queue-card-time"
                  title={formatDateTime(action.updated_at || action.created_at)}
                >
                  {formatRelativeTime(action.updated_at || action.created_at)}
                </span>
              </div>
            </button>
          </li>
        );
      })}
    </ul>
  );
}
