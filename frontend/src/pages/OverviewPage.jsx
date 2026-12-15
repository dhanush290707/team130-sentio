import { useMemo } from 'react';
import { Link } from 'react-router-dom';
import {
  Activity,
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  ChevronRight,
  ClipboardList,
  Clock,
  Inbox,
  RefreshCw,
  Users,
} from 'lucide-react';
import {
  DEFAULT_PENDING_ALERTS_PARAMS,
  DEFAULT_SUPPORT_ACTIONS_PARAMS,
} from '../api/overview.js';
import { invalidateOverviewQueries } from '../api/queryClient.js';
import {
  useDashboardQuery,
  usePendingAlertsQuery,
  useSupportActionsQuery,
} from '../hooks/useOverviewQueries.js';
import { formatApiError } from '../utils/errors.js';
import {
  formatActivityLabel,
  formatDateTime,
  formatIssueTitle,
  formatObservationSummary,
  formatRelativeTime,
  getSignalSourceInfo,
  getStudentInitials,
  getSupportActionSourceInfo,
} from '../utils/format.js';
import './OverviewPage.css';

function getActionStatusClass(status) {
  if (status === 'Resolved') return 'status-pill status-pill-resolved';
  if (status === 'Failed') return 'status-pill status-pill-failed';
  if (status === 'Open' || status === 'In Progress' || status === 'Pending') {
    return 'status-pill status-pill-active';
  }
  return 'status-pill';
}

export default function OverviewPage() {
  const dashboardQuery = useDashboardQuery();
  const alertsQuery = usePendingAlertsQuery(DEFAULT_PENDING_ALERTS_PARAMS);
  const actionsQuery = useSupportActionsQuery(DEFAULT_SUPPORT_ACTIONS_PARAMS);

  const dashboard = dashboardQuery.data;
  const pendingAlertsData = alertsQuery.data;
  const supportActionsData = actionsQuery.data;

  const isAnyFetching =
    dashboardQuery.isFetching || alertsQuery.isFetching || actionsQuery.isFetching;
  const hasAnyCachedData = Boolean(dashboard || pendingAlertsData || supportActionsData);

  const lastRefreshedIso = useMemo(() => {
    const latestMs = Math.max(
      dashboardQuery.dataUpdatedAt || 0,
      alertsQuery.dataUpdatedAt || 0,
      actionsQuery.dataUpdatedAt || 0,
    );
    return latestMs > 0 ? new Date(latestMs).toISOString() : null;
  }, [
    dashboardQuery.dataUpdatedAt,
    alertsQuery.dataUpdatedAt,
    actionsQuery.dataUpdatedAt,
  ]);

  const topPendingAlerts = useMemo(() => {
    return (pendingAlertsData?.items || []).slice(0, 5);
  }, [pendingAlertsData]);

  const totalPendingCount =
    pendingAlertsData?.total ?? dashboard?.pending_reviews ?? topPendingAlerts.length;

  const recentSupportActions = useMemo(() => {
    const items = supportActionsData?.items || [];
    return [...items]
      .sort((a, b) => {
        const aTerminal =
          a.status === 'Resolved' ||
          a.status === 'Closed Incomplete' ||
          a.status === 'Closed Skipped';
        const bTerminal =
          b.status === 'Resolved' ||
          b.status === 'Closed Incomplete' ||
          b.status === 'Closed Skipped';
        if (aTerminal !== bTerminal) return aTerminal ? 1 : -1;
        return new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime();
      })
      .slice(0, 6);
  }, [supportActionsData]);

  const recentActivity = useMemo(() => {
    return (dashboard?.recent_activity || []).slice(0, 6);
  }, [dashboard]);

  const allFailedWithoutData =
    !hasAnyCachedData &&
    dashboardQuery.isError &&
    alertsQuery.isError &&
    actionsQuery.isError;

  const handleManualRefresh = () => {
    invalidateOverviewQueries();
  };

  return (
    <div className="overview-page">
      <header className="overview-header">
        <div>
          <h1 className="overview-title">Overview</h1>
          <p className="overview-subtitle">
            See who needs support today and coordinate timely follow-up across departments.
          </p>
        </div>

        <div className="overview-actions">
          <span className="last-updated-text">
            {lastRefreshedIso
              ? isAnyFetching
                ? `Last updated ${formatDateTime(lastRefreshedIso)} · Refreshing…`
                : `Last updated ${formatDateTime(lastRefreshedIso)}`
              : isAnyFetching
                ? 'Loading workspace data…'
                : 'Not yet refreshed'}
          </span>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={handleManualRefresh}
            disabled={isAnyFetching}
          >
            <RefreshCw size={15} aria-hidden="true" />
            <span>{isAnyFetching && hasAnyCachedData ? 'Refreshing…' : 'Refresh'}</span>
          </button>
        </div>
      </header>

      {allFailedWithoutData && (
        <div className="error-banner" role="alert">
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <AlertCircle size={18} aria-hidden="true" />
            <span>
              {formatApiError(
                dashboardQuery.error || alertsQuery.error || actionsQuery.error,
                'Unable to load overview data from the Sentio API.',
              )}
            </span>
          </div>
          <button type="button" className="btn btn-secondary" onClick={handleManualRefresh}>
            Retry
          </button>
        </div>
      )}

      {/* Operational Summary KPIs */}
      <section aria-label="Operational summary">
        {dashboardQuery.isPending && !dashboard ? (
          <div className="kpi-grid" aria-busy="true">
            {Array.from({ length: 5 }).map((_, idx) => (
              <div key={idx} className="card kpi-card">
                <div className="skeleton-line" style={{ width: '65%' }} />
                <div className="skeleton-value" />
                <div className="skeleton-line" style={{ width: '50%' }} />
              </div>
            ))}
          </div>
        ) : dashboardQuery.isError && !dashboard ? (
          <div className="card panel-state" role="alert">
            <span>
              Operational summary unavailable: {formatApiError(dashboardQuery.error)}
            </span>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => dashboardQuery.refetch()}
            >
              Retry
            </button>
          </div>
        ) : dashboard ? (
          <div className="kpi-grid">
            <article className="card kpi-card">
              <div className="kpi-header">
                <span className="kpi-label">Total students</span>
                <Users size={18} className="kpi-icon" aria-hidden="true" />
              </div>
              <div className="kpi-value">{dashboard.total_students}</div>
              <div className="kpi-caption">Students in synthetic cohort</div>
            </article>

            <article className="card kpi-card kpi-card-attention">
              <div className="kpi-header">
                <span className="kpi-label">Pending reviews</span>
                <Clock size={18} className="kpi-icon-amber" aria-hidden="true" />
              </div>
              <div className="kpi-value">{dashboard.pending_reviews}</div>
              <div className="kpi-caption">Ready for your decision</div>
            </article>

            <article className="card kpi-card">
              <div className="kpi-header">
                <span className="kpi-label">Active actions</span>
                <ClipboardList size={18} className="kpi-icon-teal" aria-hidden="true" />
              </div>
              <div className="kpi-value">{dashboard.active_support_actions}</div>
              <div className="kpi-caption">Outreach in progress</div>
            </article>

            <article className="card kpi-card">
              <div className="kpi-header">
                <span className="kpi-label">Completed actions</span>
                <CheckCircle2 size={18} className="kpi-icon-teal" aria-hidden="true" />
              </div>
              <div className="kpi-value">{dashboard.completed_support_actions}</div>
              <div className="kpi-caption">Resolved support referrals</div>
            </article>

            <article className="card kpi-card">
              <div className="kpi-header">
                <span className="kpi-label">Unresolved requests</span>
                <Inbox size={18} className="kpi-icon" aria-hidden="true" />
              </div>
              <div className="kpi-value">{dashboard.unresolved_support_requests}</div>
              <div className="kpi-caption">Open student inquiries</div>
            </article>
          </div>
        ) : null}
      </section>

      {/* Main Content Grid */}
      <div className="overview-grid">
        {/* Requires Your Attention */}
        <section className="card panel-card" aria-labelledby="attention-heading">
          <div className="panel-header">
            <div className="panel-title-group">
              <h2 id="attention-heading" className="panel-title">
                Requires your attention
              </h2>
              <p className="panel-subtitle">
                {pendingAlertsData
                  ? `Showing ${topPendingAlerts.length} of ${totalPendingCount} pending alerts ordered by review priority and wait time`
                  : 'Pending coordinator reviews requiring human verification'}
              </p>
            </div>
            <Link to="/workspace" className="panel-link">
              <span>View all</span>
              <ArrowRight size={14} aria-hidden="true" />
            </Link>
          </div>

          {alertsQuery.isError && pendingAlertsData && (
            <div className="panel-refresh-warning" role="status">
              <span>Background refresh failed: {formatApiError(alertsQuery.error)}</span>
              <button
                type="button"
                className="panel-link"
                style={{ background: 'none', border: 0, cursor: 'pointer', padding: 0 }}
                onClick={() => alertsQuery.refetch()}
              >
                Retry
              </button>
            </div>
          )}

          {alertsQuery.isPending && !pendingAlertsData ? (
            <div className="panel-state" aria-busy="true">
              {Array.from({ length: 4 }).map((_, idx) => (
                <div key={idx} style={{ width: '100%', display: 'grid', gap: '8px' }}>
                  <div className="skeleton-line" style={{ width: '45%' }} />
                  <div className="skeleton-line" style={{ width: '90%' }} />
                </div>
              ))}
            </div>
          ) : alertsQuery.isError && !pendingAlertsData ? (
            <div className="panel-state" role="alert">
              <span>Unable to load pending alerts: {formatApiError(alertsQuery.error)}</span>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => alertsQuery.refetch()}
              >
                Retry
              </button>
            </div>
          ) : topPendingAlerts.length === 0 ? (
            <div className="panel-state">
              <span>No pending alerts currently require coordinator review.</span>
            </div>
          ) : (
            <ul className="attention-cards" role="list">
              {topPendingAlerts.map((alert) => {
                const prio = (alert.operational_priority || 'low').toLowerCase();
                const initials = getStudentInitials(alert.student_name);
                const issueTitle = formatIssueTitle(alert);
                const description = formatObservationSummary(alert.concise_summary);
                const signalInfo = getSignalSourceInfo(alert.signal_source);

                return (
                  <li key={alert.id} className="attention-cards-item">
                    <Link
                      to={`/workspace?alert=${encodeURIComponent(alert.id)}`}
                      className="alert-card-link"
                    >
                      <article className={`alert-card alert-card-${prio}`}>
                        <div className="alert-card-header">
                          <div className="alert-student-group">
                            <span className="student-avatar" aria-hidden="true">
                              {initials}
                            </span>
                            <div className="alert-student-text">
                              <span className="student-name">{alert.student_name}</span>
                              <span className="student-meta">
                                {alert.student_id} · {alert.department}
                              </span>
                            </div>
                          </div>

                          <div className="alert-card-right">
                            <span
                              className={`priority-badge priority-${prio}`}
                              title="Operational review urgency based on documented support needs."
                            >
                              {prio} priority
                            </span>
                            <ChevronRight
                              size={16}
                              className="alert-card-chevron"
                              aria-hidden="true"
                            />
                          </div>
                        </div>

                        <div className="alert-card-body">
                          <h3 className="alert-card-title">{issueTitle}</h3>
                          <p className="alert-card-description">{description}</p>
                        </div>

                        <div className="alert-card-footer">
                          <span className={`signal-pill signal-pill-${signalInfo.kind}`}>
                            {signalInfo.label}
                          </span>
                          <span className="attention-time" title={formatDateTime(alert.created_at)}>
                            Flagged {formatRelativeTime(alert.created_at)}
                          </span>
                        </div>
                      </article>
                    </Link>
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        {/* Right Side Stack: Support Coordination + Recent Activity */}
        <div className="overview-side-stack">
          <section className="card panel-card" aria-labelledby="coordination-heading">
            <div className="panel-header">
              <div className="panel-title-group">
                <h2 id="coordination-heading" className="panel-title">
                  Support coordination
                </h2>
                <p className="panel-subtitle">
                  Department referrals and historical baseline records
                </p>
              </div>
              <Link to="/workspace?tab=actions" className="panel-link">
                <span>View all</span>
                <ArrowRight size={14} aria-hidden="true" />
              </Link>
            </div>

            {actionsQuery.isError && supportActionsData && (
              <div className="panel-refresh-warning" role="status">
                <span>Background refresh failed: {formatApiError(actionsQuery.error)}</span>
                <button
                  type="button"
                  className="panel-link"
                  style={{ background: 'none', border: 0, cursor: 'pointer', padding: 0 }}
                  onClick={() => actionsQuery.refetch()}
                >
                  Retry
                </button>
              </div>
            )}

            {dashboard && (
              <div className="coordination-counts">
                <div className="coord-stat">
                  <span className="coord-stat-label">Active</span>
                  <span className="coord-stat-value">{dashboard.active_support_actions}</span>
                </div>
                <div className="coord-stat">
                  <span className="coord-stat-label">Completed</span>
                  <span className="coord-stat-value">{dashboard.completed_support_actions}</span>
                </div>
              </div>
            )}

            {actionsQuery.isPending && !supportActionsData ? (
              <div className="panel-state" aria-busy="true">
                {Array.from({ length: 3 }).map((_, idx) => (
                  <div key={idx} style={{ width: '100%', display: 'grid', gap: '6px' }}>
                    <div className="skeleton-line" style={{ width: '60%' }} />
                    <div className="skeleton-line" style={{ width: '80%' }} />
                  </div>
                ))}
              </div>
            ) : actionsQuery.isError && !supportActionsData ? (
              <div className="panel-state" role="alert">
                <span>
                  Unable to load support actions: {formatApiError(actionsQuery.error)}
                </span>
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => actionsQuery.refetch()}
                >
                  Retry
                </button>
              </div>
            ) : recentSupportActions.length === 0 ? (
              <div className="panel-state">
                <span>No support actions recorded yet.</span>
              </div>
            ) : (
              <ul className="compact-list" role="list">
                {recentSupportActions.map((action) => {
                  const sourceInfo = getSupportActionSourceInfo(action);
                  return (
                    <li key={action.id} className="compact-item">
                      <div className="compact-item-row">
                        <span className="compact-title">
                          {action.student_name || action.student_id} · {action.assigned_department}
                        </span>
                        <span className={getActionStatusClass(action.status)}>{action.status}</span>
                      </div>

                      <div className="compact-item-row">
                        <span
                          className={
                            sourceInfo.kind === 'historical_seed'
                              ? 'source-pill-seeded'
                              : 'source-pill-servicenow'
                          }
                          title={sourceInfo.detail}
                        >
                          {sourceInfo.label}
                        </span>
                        <span
                          className="compact-sub"
                          title={formatDateTime(action.updated_at || action.created_at)}
                        >
                          {action.student_id} ·{' '}
                          {formatRelativeTime(action.updated_at || action.created_at)}
                        </span>
                      </div>

                      <div className="compact-item-row">
                        <span
                          className="compact-sub"
                          style={{
                            maxWidth: '72%',
                            overflow: 'hidden',
                            textOverflow: 'ellipsis',
                            whiteSpace: 'nowrap',
                          }}
                        >
                          {action.short_description}
                        </span>
                        <Link
                          to={`/workspace?tab=actions&action=${encodeURIComponent(action.id)}&alert=${encodeURIComponent(action.alert_id)}`}
                          className="panel-link"
                        >
                          <span>Open</span>
                          <ArrowRight size={12} aria-hidden="true" />
                        </Link>
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
          </section>

          <section className="card panel-card" aria-labelledby="activity-heading">
            <div className="panel-header">
              <div className="panel-title-group">
                <h2 id="activity-heading" className="panel-title">
                  Recent activity
                </h2>
                <p className="panel-subtitle">Latest coordinator decisions and task updates</p>
              </div>
              <Activity size={16} className="kpi-icon" aria-hidden="true" />
            </div>

            {dashboardQuery.isPending && !dashboard ? (
              <div className="panel-state" aria-busy="true">
                {Array.from({ length: 3 }).map((_, idx) => (
                  <div key={idx} className="skeleton-line" style={{ width: '85%' }} />
                ))}
              </div>
            ) : dashboardQuery.isError && !dashboard ? (
              <div className="panel-state" role="alert">
                <span>Activity log unavailable: {formatApiError(dashboardQuery.error)}</span>
              </div>
            ) : recentActivity.length === 0 ? (
              <div className="panel-state">
                <span>No recent activity events recorded.</span>
              </div>
            ) : (
              <ul className="compact-list" role="list">
                {recentActivity.map((item) => (
                  <li key={item.id} className="compact-item">
                    <div className="activity-row">
                      <div>
                        <div className="compact-title">{formatActivityLabel(item)}</div>
                        <div className="compact-sub">
                          {item.entity_id} · by {item.actor}
                        </div>
                      </div>
                      <span
                        className="compact-sub"
                        style={{ flexShrink: 0 }}
                        title={formatDateTime(item.created_at)}
                      >
                        {formatRelativeTime(item.created_at)}
                      </span>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
