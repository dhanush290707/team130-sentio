import { useMemo } from 'react';
import { Link } from 'react-router-dom';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  AlertCircle,
  ArrowRight,
  BellRing,
  CheckCircle2,
  ClipboardCheck,
  Info,
  Percent,
  RefreshCw,
} from 'lucide-react';
import { invalidateInsightsQueries } from '../api/queryClient.js';
import { useImpactQuery } from '../hooks/useInsightsQueries.js';
import { useDashboardQuery } from '../hooks/useOverviewQueries.js';
import { formatApiError } from '../utils/errors.js';
import { formatDateTime } from '../utils/format.js';
import './InsightsPage.css';

const PALETTE = {
  navy: '#10243A',
  navyMid: '#1E4268',
  teal: '#0D9488',
  tealSoft: '#0F766E',
  amber: '#D97706',
  slate: '#64748B',
  slateLight: '#94A3B8',
};

function InsightsTooltip({ active, payload, labelFormatter }) {
  if (!active || !payload || payload.length === 0) return null;
  const item = payload[0];
  const row = item?.payload;
  const title = labelFormatter ? labelFormatter(row) : row?.label || item?.name;

  return (
    <div className="insights-tooltip">
      <div className="insights-tooltip-title">{title}</div>
      <div className="insights-tooltip-row">
        <span>Count</span>
        <span className="insights-tooltip-value">{item?.value ?? 0}</span>
      </div>
      {row?.detail && (
        <div style={{ marginTop: '3px', color: 'var(--color-text-muted)' }}>{row.detail}</div>
      )}
    </div>
  );
}

function InsightsChartCard({ title, subtitle, footnote, children, rightMeta = null }) {
  return (
    <article className="card insights-card">
      <header className="insights-card-header">
        <div>
          <h2 className="insights-card-title">{title}</h2>
          {subtitle && <p className="insights-card-subtitle">{subtitle}</p>}
        </div>
        {rightMeta}
      </header>
      <div className="insights-card-body">{children}</div>
      {footnote && <footer className="insights-card-footnote">{footnote}</footer>}
    </article>
  );
}

function formatPct(value, total) {
  if (!total || total <= 0) return '0%';
  return `${Math.round((value / total) * 1000) / 10}%`;
}

export default function InsightsPage() {
  const dashboardQuery = useDashboardQuery();
  const impactQuery = useImpactQuery();

  const dashboard = dashboardQuery.data;
  const impact = impactQuery.data;

  const isAnyFetching = dashboardQuery.isFetching || impactQuery.isFetching;
  const hasAnyCachedData = Boolean(dashboard || impact);
  const isInitialLoading = !hasAnyCachedData && (dashboardQuery.isLoading || impactQuery.isLoading);

  const lastRefreshedIso = useMemo(() => {
    const latestMs = Math.max(
      dashboardQuery.dataUpdatedAt || 0,
      impactQuery.dataUpdatedAt || 0,
    );
    return latestMs > 0 ? new Date(latestMs).toISOString() : null;
  }, [dashboardQuery.dataUpdatedAt, impactQuery.dataUpdatedAt]);

  const totalAlerts =
    impact?.total_alerts_processed ?? dashboard?.total_alerts ?? 0;

  const reviewedAlerts = useMemo(() => {
    if (typeof impact?.reviewed_alerts === 'number') return impact.reviewed_alerts;
    if (!dashboard) return 0;
    return (dashboard.approved_alerts || 0) + (dashboard.dismissed_alerts || 0);
  }, [impact, dashboard]);

  const reviewCompletionPct = useMemo(() => {
    if (typeof impact?.review_completion_rate_pct === 'number') {
      return impact.review_completion_rate_pct;
    }
    if (!totalAlerts) return 0;
    return Math.round((reviewedAlerts / totalAlerts) * 1000) / 10;
  }, [impact, totalAlerts, reviewedAlerts]);

  const completedSupportActions =
    impact?.support_action_status_distribution?.completed ??
    dashboard?.completed_support_actions ??
    0;

  const activeSupportActions =
    impact?.support_action_status_distribution?.active ??
    dashboard?.active_support_actions ??
    0;

  // 1. Alert review status donut data
  const reviewStatusData = useMemo(() => {
    const dist = impact?.review_status_distribution || {};
    const pending = dist.pending_coordinator_review ?? dashboard?.pending_reviews ?? 0;
    const approved = dist.approved ?? dashboard?.approved_alerts ?? 0;
    const dismissed = dist.dismissed ?? dashboard?.dismissed_alerts ?? 0;
    const superseded = dist.superseded ?? 0;

    const rows = [
      { key: 'pending', label: 'Pending Review', value: pending, color: PALETTE.amber },
      { key: 'approved', label: 'Approved', value: approved, color: PALETTE.teal },
      { key: 'dismissed', label: 'Dismissed', value: dismissed, color: PALETTE.slate },
    ];
    if (superseded > 0) {
      rows.push({
        key: 'superseded',
        label: 'Superseded',
        value: superseded,
        color: PALETTE.slateLight,
      });
    }
    return rows;
  }, [impact, dashboard]);

  // 2. Department-wise support distribution (SupportAction.assigned_department)
  const departmentSupportData = useMemo(() => {
    const dist = impact?.support_department_distribution || {};
    return Object.entries(dist)
      .map(([department, count]) => ({
        label: department,
        value: count,
      }))
      .sort((a, b) => b.value - a.value || a.label.localeCompare(b.label));
  }, [impact]);

  // 3. Operational priority distribution
  const priorityData = useMemo(() => {
    const dist = dashboard?.priority_distribution || {};
    const rows = [
      {
        label: 'High',
        value: dist.high || 0,
        color: PALETTE.amber,
        detail: '14+ days waiting or 2+ unresolved requests',
      },
      {
        label: 'Medium',
        value: dist.medium || 0,
        color: PALETTE.navy,
        detail: 'Explicit request, 1+ unresolved request, or 7+ days waiting',
      },
      {
        label: 'Low',
        value: dist.low || 0,
        color: PALETTE.teal,
        detail: 'Baseline observation for coordinator awareness',
      },
    ];
    if (dist.none > 0) {
      rows.push({
        label: 'None',
        value: dist.none,
        color: PALETTE.slateLight,
      });
    }
    return rows;
  }, [dashboard]);

  // 4. Active vs Completed support actions
  const actionStatusData = useMemo(() => {
    const dist = impact?.support_action_status_distribution || {};
    const otherClosed = dist.other_closed || 0;
    const rows = [
      {
        label: 'Active',
        value: activeSupportActions,
        color: PALETTE.amber,
        detail: 'Open, New, Pending, or In Progress tasks',
      },
      {
        label: 'Completed',
        value: completedSupportActions,
        color: PALETTE.teal,
        detail: 'Tasks marked Resolved (administrative closure only)',
      },
    ];
    if (otherClosed > 0) {
      rows.push({
        label: 'Closed (Other)',
        value: otherClosed,
        color: PALETTE.slate,
        detail: 'Closed Incomplete, Closed Skipped, or Failed',
      });
    }
    return rows;
  }, [impact, activeSupportActions, completedSupportActions]);

  // 5. Aggregate documented support signal distribution
  const signalSourceData = useMemo(() => {
    const dist = impact?.signal_source_distribution || {};
    const rows = [
      {
        label: 'Support Needs',
        value: dist.support_request || 0,
        color: PALETTE.navy,
        detail: 'Repeated, unresolved, delayed, or explicitly reported needs',
      },
      {
        label: 'Engagement',
        value: dist.engagement_observation || 0,
        color: PALETTE.teal,
        detail: 'Consented multi-week engagement trend observations only',
      },
      {
        label: 'Combined',
        value: dist.mixed || 0,
        color: PALETTE.navyMid,
        detail: 'Alerts citing both support requests and consented engagement',
      },
    ];
    if (dist.unclassified > 0) {
      rows.push({
        label: 'Other / None',
        value: dist.unclassified,
        color: PALETTE.slateLight,
      });
    }
    return rows;
  }, [impact]);

  // 6. AI recommendation provenance
  const provenanceData = useMemo(() => {
    const dist = impact?.ai_provenance_distribution || {};
    const rows = [
      {
        label: 'NVIDIA Nemotron',
        value: dist.nvidia_nim || 0,
        color: PALETTE.teal,
        detail: 'Live NVIDIA NIM Nemotron JSON recommendations grounded via FAISS RAG',
      },
      {
        label: 'Deterministic Seeded',
        value: dist.deterministic_seeded || 0,
        color: PALETTE.navy,
        detail: 'Rule-template & seeded baseline recommendations (non-LLM)',
      },
      {
        label: 'Fallback Logic',
        value: dist.rule_based_fallback || 0,
        color: PALETTE.amber,
        detail: 'Deterministic fallback applied after inference or validation block',
      },
    ];
    if (dist.unverified > 0) {
      rows.push({
        label: 'Unverified',
        value: dist.unverified,
        color: PALETTE.slateLight,
      });
    }
    return rows;
  }, [impact]);

  // 7. Historical seeded vs ServiceNow support action source
  const actionOriginData = useMemo(() => {
    const dist = impact?.support_action_source_distribution || {};
    return [
      {
        label: 'Historical Seeded',
        value: dist.historical_seed || 0,
        color: PALETTE.slate,
        detail: 'Synthetic baseline history only — not live ServiceNow tasks',
      },
      {
        label: 'ServiceNow Mock',
        value: dist.mock || 0,
        color: PALETTE.teal,
        detail: 'Simulated ServiceNow sandbox tasks approved in Sentio',
      },
      {
        label: 'ServiceNow Live',
        value: dist.live || 0,
        color: PALETTE.navy,
        detail: 'Actual ServiceNow Flow Designer support tasks',
      },
    ];
  }, [impact]);

  const hasError = dashboardQuery.isError || impactQuery.isError;
  const activeError = dashboardQuery.error || impactQuery.error;

  const handleRefresh = () => {
    invalidateInsightsQueries();
  };

  return (
    <div className="insights-page">
      <header className="insights-header">
        <div>
          <h1 className="insights-title">Insights</h1>
          <p className="insights-subtitle">
            Summary of coordinator decisions, departmental routing, and how recommendations were produced.
          </p>
        </div>

        <div className="insights-actions">
          <span className="insights-updated-text">
            {lastRefreshedIso
              ? isAnyFetching
                ? `Last updated ${formatDateTime(lastRefreshedIso)} · Refreshing…`
                : `Last updated ${formatDateTime(lastRefreshedIso)}`
              : isAnyFetching
                ? 'Loading insights…'
                : 'Not yet refreshed'}
          </span>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={handleRefresh}
            disabled={isAnyFetching}
          >
            <RefreshCw size={15} aria-hidden="true" />
            <span>{isAnyFetching && hasAnyCachedData ? 'Refreshing…' : 'Refresh'}</span>
          </button>
          <Link to="/workspace" className="btn btn-primary">
            <span>Open Workspace</span>
            <ArrowRight size={15} aria-hidden="true" />
          </Link>
        </div>
      </header>

      {hasError && (
        <div className="insights-error-banner" role="alert">
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <AlertCircle size={18} aria-hidden="true" />
            <span>{formatApiError(activeError, 'Unable to load coordination insights.')}</span>
          </div>
          <button type="button" className="btn btn-secondary" onClick={handleRefresh}>
            Retry
          </button>
        </div>
      )}

      {/* Top KPI Row */}
      <section className="insights-kpi-grid" aria-label="Operational insights summary">
        <div className="card insights-kpi-card">
          <div className="insights-kpi-top">
            <span className="insights-kpi-label">Total alerts</span>
            <BellRing size={17} color={PALETTE.navy} aria-hidden="true" />
          </div>
          {isInitialLoading ? (
            <div className="skeleton-value" />
          ) : (
            <div className="insights-kpi-value">{totalAlerts}</div>
          )}
          <div className="insights-kpi-caption">
            {dashboard?.pending_reviews ?? 0} awaiting coordinator review
          </div>
        </div>

        <div className="card insights-kpi-card">
          <div className="insights-kpi-top">
            <span className="insights-kpi-label">Reviewed alerts</span>
            <ClipboardCheck size={17} color={PALETTE.teal} aria-hidden="true" />
          </div>
          {isInitialLoading ? (
            <div className="skeleton-value" />
          ) : (
            <div className="insights-kpi-value">{reviewedAlerts}</div>
          )}
          <div className="insights-kpi-caption">
            {dashboard?.approved_alerts ?? 0} approved · {dashboard?.dismissed_alerts ?? 0} dismissed
          </div>
        </div>

        <div className="card insights-kpi-card">
          <div className="insights-kpi-top">
            <span className="insights-kpi-label">Review completion</span>
            <Percent size={17} color={PALETTE.navyMid} aria-hidden="true" />
          </div>
          {isInitialLoading ? (
            <div className="skeleton-value" />
          ) : (
            <div className="insights-kpi-value">{reviewCompletionPct}%</div>
          )}
          <div className="insights-kpi-caption">
            {reviewedAlerts} of {totalAlerts} total alerts reviewed
          </div>
        </div>

        <div className="card insights-kpi-card">
          <div className="insights-kpi-top">
            <span className="insights-kpi-label">Completed support actions</span>
            <CheckCircle2 size={17} color={PALETTE.teal} aria-hidden="true" />
          </div>
          {isInitialLoading ? (
            <div className="skeleton-value" />
          ) : (
            <div className="insights-kpi-value">{completedSupportActions}</div>
          )}
          <div className="insights-kpi-caption">
            {activeSupportActions} currently active ({impact?.support_action_source_distribution?.historical_seed ?? 0} seeded baseline)
          </div>
        </div>
      </section>

      {/* Highlighted Key Operational Takeaways */}
      {!isInitialLoading && (impact || dashboard) && (
        <section className="card insights-highlights-strip" aria-label="Key operational highlights">
          <div className="insight-highlight-item">
            <span className="insight-highlight-title">Triage status</span>
            <p className="insight-highlight-text">
              <strong>{reviewedAlerts}</strong> of <strong>{totalAlerts}</strong> alerts have a
              documented coordinator decision ({reviewCompletionPct}%), leaving{' '}
              <strong>{dashboard?.pending_reviews ?? 0}</strong> pending review.
            </p>
          </div>
          <div className="insight-highlight-item">
            <span className="insight-highlight-title">Recommendation sources</span>
            <p className="insight-highlight-text">
              <strong>{impact?.ai_provenance_distribution?.nvidia_nim ?? 0}</strong> generated by
              NVIDIA Nemotron with RAG ·{' '}
              <strong>
                {(impact?.ai_provenance_distribution?.deterministic_seeded ?? 0) +
                  (impact?.ai_provenance_distribution?.rule_based_fallback ?? 0)}
              </strong>{' '}
              deterministic or fallback.
            </p>
          </div>
          <div className="insight-highlight-item">
            <span className="insight-highlight-title">Workflow provenance</span>
            <p className="insight-highlight-text">
              <strong>{impact?.support_action_source_distribution?.live ?? 0}</strong> live
              ServiceNow tasks ·{' '}
              <strong>{impact?.support_action_source_distribution?.mock ?? 0}</strong> sandbox mock ·{' '}
              <strong>{impact?.support_action_source_distribution?.historical_seed ?? 0}</strong>{' '}
              seeded baseline.
            </p>
          </div>
        </section>
      )}

      {/* Main Analytics Grid */}
      {isInitialLoading ? (
        <div className="insights-charts-grid" aria-busy="true">
          {[1, 2, 3, 4].map((idx) => (
            <div key={idx} className="card" style={{ padding: 'var(--space-5)', height: '280px' }}>
              <div className="skeleton-line" style={{ width: '45%', marginBottom: '16px' }} />
              <div className="skeleton-line" style={{ width: '100%', height: '180px' }} />
            </div>
          ))}
        </div>
      ) : (
        <section className="insights-charts-grid" aria-label="Operational charts">
          {/* 1. Alert Review Status Donut */}
          <InsightsChartCard
            title="Alert Review Status"
            subtitle="Coordinator triage progress across all synthetic alerts"
            footnote="All alerts begin pending human review; coordinator approval is required before routing."
          >
            {totalAlerts === 0 ? (
              <div className="insights-empty-state">No alerts recorded in this workspace.</div>
            ) : (
              <div className="donut-layout">
                <div className="donut-chart-box">
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie
                        data={reviewStatusData}
                        dataKey="value"
                        nameKey="label"
                        cx="50%"
                        cy="50%"
                        innerRadius={56}
                        outerRadius={82}
                        paddingAngle={2}
                        stroke="none"
                      >
                        {reviewStatusData.map((entry) => (
                          <Cell key={entry.key} fill={entry.color} />
                        ))}
                      </Pie>
                      <Tooltip content={<InsightsTooltip />} />
                    </PieChart>
                  </ResponsiveContainer>
                  <div className="donut-center">
                    <span className="donut-center-value">{reviewCompletionPct}%</span>
                    <span className="donut-center-label">Reviewed</span>
                  </div>
                </div>

                <ul className="legend-list">
                  {reviewStatusData.map((item) => (
                    <li key={item.key} className="legend-item">
                      <span className="legend-label-group">
                        <span className="legend-swatch" style={{ backgroundColor: item.color }} />
                        <span>{item.label}</span>
                      </span>
                      <span className="legend-metric">
                        {item.value}
                        <span className="legend-pct">{formatPct(item.value, totalAlerts)}</span>
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </InsightsChartCard>

          {/* 2. Department-Wise Support Distribution */}
          <InsightsChartCard
            title="Department Support Distribution"
            subtitle="Support actions routed across university service teams"
            footnote={`Covers ${impact?.support_action_source_distribution?.historical_seed ?? 0} seeded history and ${(impact?.support_action_source_distribution?.mock ?? 0) + (impact?.support_action_source_distribution?.live ?? 0)} coordinator-approved tasks.`}
          >
            {departmentSupportData.length === 0 ? (
              <div className="insights-empty-state">No routed support actions available yet.</div>
            ) : (
              <div className="bar-chart-box-tall">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={departmentSupportData}
                    layout="vertical"
                    margin={{ top: 8, right: 24, left: 6, bottom: 8 }}
                  >
                    <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke="#E2E8F0" />
                    <XAxis type="number" allowDecimals={false} tick={{ fontSize: 13, fill: '#475569' }} />
                    <YAxis
                      type="category"
                      dataKey="label"
                      width={185}
                      tick={{ fontSize: 13, fill: '#0F172A' }}
                    />
                    <Tooltip content={<InsightsTooltip />} />
                    <Bar dataKey="value" fill={PALETTE.navy} radius={[0, 4, 4, 0]} barSize={20} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </InsightsChartCard>

          {/* 3. Operational Priority Distribution */}
          <InsightsChartCard
            title="Operational Priority Distribution"
            subtitle="Review urgency across documented alerts"
            footnote="Operational priority reflects support delays and request counts, not clinical severity."
          >
            {totalAlerts === 0 ? (
              <div className="insights-empty-state">No alerts available for priority grouping.</div>
            ) : (
              <div className="bar-chart-box">
                <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={priorityData} margin={{ top: 10, right: 16, left: -10, bottom: 8 }}>
                    <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#E2E8F0" />
                    <XAxis dataKey="label" tick={{ fontSize: 13, fill: '#0F172A' }} />
                    <YAxis allowDecimals={false} tick={{ fontSize: 13, fill: '#475569' }} />
                    <Tooltip content={<InsightsTooltip />} />
                    <Bar dataKey="value" radius={[4, 4, 0, 0]} barSize={44}>
                      {priorityData.map((entry) => (
                        <Cell key={entry.label} fill={entry.color} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </InsightsChartCard>

          {/* 4. Active vs Completed Support Actions */}
          <InsightsChartCard
            title="Active vs. Completed Support Actions"
            subtitle="Task resolution status across routed support workflows"
            footnote="Task completion denotes administrative closure only and does not imply student wellbeing outcomes."
          >
            {activeSupportActions + completedSupportActions === 0 ? (
              <div className="insights-empty-state">No support action records in this session.</div>
            ) : (
              <div className="bar-chart-box">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={actionStatusData} margin={{ top: 10, right: 16, left: -10, bottom: 8 }}>
                    <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#E2E8F0" />
                    <XAxis dataKey="label" tick={{ fontSize: 13, fill: '#0F172A' }} />
                    <YAxis allowDecimals={false} tick={{ fontSize: 13, fill: '#475569' }} />
                    <Tooltip content={<InsightsTooltip />} />
                    <Bar dataKey="value" radius={[4, 4, 0, 0]} barSize={52}>
                      {actionStatusData.map((entry) => (
                        <Cell key={entry.label} fill={entry.color} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </InsightsChartCard>

          {/* 5. Documented Support Signal Distribution */}
          <InsightsChartCard
            title="Documented Support Signal Distribution"
            subtitle="Primary rule categories triggering alerts with consent respected"
            footnote="Engagement observations without consent are excluded from server-side aggregates."
          >
            {totalAlerts === 0 ? (
              <div className="insights-empty-state">No documented alert signals available.</div>
            ) : (
              <div className="bar-chart-box">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={signalSourceData} margin={{ top: 10, right: 16, left: -10, bottom: 8 }}>
                    <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#E2E8F0" />
                    <XAxis dataKey="label" tick={{ fontSize: 13, fill: '#0F172A' }} />
                    <YAxis allowDecimals={false} tick={{ fontSize: 13, fill: '#475569' }} />
                    <Tooltip content={<InsightsTooltip />} />
                    <Bar dataKey="value" radius={[4, 4, 0, 0]} barSize={46}>
                      {signalSourceData.map((entry) => (
                        <Cell key={entry.label} fill={entry.color} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </InsightsChartCard>

          {/* 6. How Recommendations Were Generated */}
          <InsightsChartCard
            title="How Recommendations Were Generated"
            subtitle="Comparison between NVIDIA Nemotron AI drafts and standard coordination templates"
            footnote="Indicates how recommendation text was prepared — not a measurement of model accuracy."
          >
            {totalAlerts === 0 ? (
              <div className="insights-empty-state">No recommendation history available yet.</div>
            ) : (
              <div className="bar-chart-box">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={provenanceData}
                    margin={{ top: 10, right: 16, left: -10, bottom: 8 }}
                  >
                    <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#E2E8F0" />
                    <XAxis dataKey="label" tick={{ fontSize: 13, fill: '#0F172A' }} />
                    <YAxis allowDecimals={false} tick={{ fontSize: 13, fill: '#475569' }} />
                    <Tooltip content={<InsightsTooltip />} />
                    <Bar dataKey="value" radius={[4, 4, 0, 0]} barSize={46}>
                      {provenanceData.map((entry) => (
                        <Cell key={entry.label} fill={entry.color} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </InsightsChartCard>
        </section>
      )}

      {/* Historical Seeded vs Live/Mock ServiceNow Distribution */}
      {!isInitialLoading && (
        <InsightsChartCard
          title="Support Coordination Origin"
          subtitle="Distinction between sample baseline records and coordinator-approved ServiceNow tasks"
          footnote="Sample baseline records are historical synthetic entries without live ServiceNow connections."
        >
          <div className="bar-chart-box" style={{ height: '180px' }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={actionOriginData}
                layout="vertical"
                margin={{ top: 8, right: 24, left: 6, bottom: 8 }}
              >
                <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke="#E2E8F0" />
                <XAxis type="number" allowDecimals={false} tick={{ fontSize: 13, fill: '#475569' }} />
                <YAxis
                  type="category"
                  dataKey="label"
                  width={160}
                  tick={{ fontSize: 13, fill: '#0F172A' }}
                />
                <Tooltip content={<InsightsTooltip />} />
                <Bar dataKey="value" radius={[0, 4, 4, 0]} barSize={22}>
                  {actionOriginData.map((entry) => (
                    <Cell key={entry.label} fill={entry.color} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
          <div className="raw-modes-row" aria-label="Support action origin counts">
            {actionOriginData.map((item) => (
              <span key={item.label} className="raw-mode-chip">
                {item.label}: {item.value}
              </span>
            ))}
          </div>
        </InsightsChartCard>
      )}

      <footer className="insights-disclaimer" role="note">
        <div className="insights-disclaimer-lead">
          <Info size={16} color={PALETTE.navy} style={{ flexShrink: 0, marginTop: '1px' }} aria-hidden="true" />
          <span>
            {impact?.disclaimer ||
              'Operational metrics reflect synthetic competition records only and require explicit Wellbeing Coordinator review before action.'}{' '}
            Operational priority, recommendation provenance, and support-action closure do not represent psychological risk, clinical diagnosis, or measured student outcomes.
          </span>
        </div>
        <span>
          Avg. open wait: <strong>{impact?.avg_unresolved_request_duration_days ?? 0} days</strong>
        </span>
      </footer>
    </div>
  );
}
