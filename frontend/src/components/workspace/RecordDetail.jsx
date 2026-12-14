import { useEffect, useId, useMemo, useRef, useState } from 'react';
import {
  Activity,
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  Cpu,
  FileText,
  Quote,
  RefreshCw,
  RotateCcw,
  Save,
  ShieldCheck,
  Sparkles,
  XCircle,
} from 'lucide-react';
import {
  useAlertActivityQuery,
  useAlertDetailQuery,
  useApproveAlertMutation,
  useDismissAlertMutation,
  useRetrySupportActionMutation,
  useStudentDetailQuery,
  useSupportActionDetailQuery,
  useSyncSupportActionMutation,
  useUpdateRecommendationMutation,
} from '../../hooks/useWorkspaceQueries.js';
import { useAuth } from '../../hooks/useAuth.js';
import { PRIORITY_OPTIONS, SUPPORT_DEPARTMENTS } from '../../utils/constants.js';
import { formatApiError } from '../../utils/errors.js';
import {
  formatActivityLabel,
  formatDateTime,
  formatIssueTitle,
  formatObservationSummary,
  formatRelativeTime,
  formatReviewStatus,
  formatRuleLabel,
  getInferenceModeInfo,
  getSignalSourceInfo,
  getStudentInitials,
  getSupportActionSourceInfo,
} from '../../utils/format.js';
import {
  buildAcademicEngagementSummary,
  buildSupportNeedOverview,
  parseRecommendationDisplay,
  partitionCoordinatorNotes,
} from '../../utils/presentation.js';
import DecisionDialog from './DecisionDialog.jsx';
import EngagementCharts from './EngagementCharts.jsx';

export default function RecordDetail({
  selectedAlertId,
  selectedActionId,
  onClearSelection,
  onAfterDecision,
}) {
  const { user } = useAuth();
  const isCoordinator = user?.role === 'coordinator';
  const detailScrollRef = useRef(null);

  const actionQuery = useSupportActionDetailQuery(selectedActionId, {
    enabled: Boolean(selectedActionId),
  });

  const effectiveAlertId = selectedAlertId || actionQuery.data?.alert_id || null;
  const alertQuery = useAlertDetailQuery(effectiveAlertId, {
    enabled: Boolean(effectiveAlertId),
  });
  const alertDetail = alertQuery.data || null;

  const effectiveStudentId =
    alertDetail?.student_id || actionQuery.data?.student_id || null;
  const studentQuery = useStudentDetailQuery(effectiveStudentId, {
    enabled: Boolean(effectiveStudentId),
  });
  const studentDetail = studentQuery.data || null;

  const [activityLimit, setActivityLimit] = useState(25);
  const activityQuery = useAlertActivityQuery(
    effectiveAlertId,
    { limit: activityLimit, offset: 0 },
    { enabled: Boolean(effectiveAlertId) },
  );

  const supportAction = alertDetail?.support_action || actionQuery.data || null;
  const recommendation = alertDetail?.recommendation || null;

  // Editable recommendation, priority override & decision state
  const [suggestedDepartment, setSuggestedDepartment] = useState('');
  const [priorityDraft, setPriorityDraft] = useState('');
  const [priorityReason, setPriorityReason] = useState('');
  const [recommendedActionText, setRecommendedActionText] = useState('');
  const [recommendationReason, setRecommendationReason] = useState('');
  const [coordinatorNotes, setCoordinatorNotes] = useState('');
  const [followUpNotes, setFollowUpNotes] = useState('');
  const [actionFeedback, setActionFeedback] = useState('');
  const [actionError, setActionError] = useState('');

  const [approveDialogOpen, setApproveDialogOpen] = useState(false);
  const [dismissDialogOpen, setDismissDialogOpen] = useState(false);
  const [dismissReason, setDismissReason] = useState('');

  const deptSelectId = useId();
  const prioritySelectId = useId();
  const priorityReasonId = useId();
  const actionTextId = useId();
  const reasonTextId = useId();
  const notesTextId = useId();
  const followUpTextId = useId();
  const dismissReasonId = useId();

  // Reset scroll position, dialogs, and feedback banner when selected record changes
  useEffect(() => {
    detailScrollRef.current?.scrollTo({ top: 0, behavior: 'auto' });
    setActivityLimit(25);
    setActionFeedback('');
    setActionError('');
    setApproveDialogOpen(false);
    setDismissDialogOpen(false);
    setDismissReason('');
  }, [effectiveAlertId, selectedActionId]);

  // Sync form draft when selected alert or recommendation updates
  useEffect(() => {
    setSuggestedDepartment(recommendation?.suggested_department || 'Student Wellbeing');
    setPriorityDraft((alertDetail?.operational_priority || 'low').toLowerCase());
    setPriorityReason('');
    setRecommendedActionText(recommendation?.recommended_support_action || '');
    setRecommendationReason(recommendation?.reason_for_recommendation || '');
    const partitioned = partitionCoordinatorNotes(alertDetail?.coordinator_notes || '');
    setCoordinatorNotes(partitioned.humanNotes);
  }, [
    alertDetail?.id,
    alertDetail?.operational_priority,
    alertDetail?.coordinator_notes,
    recommendation?.updated_at,
    recommendation?.suggested_department,
    recommendation?.recommended_support_action,
    recommendation?.reason_for_recommendation,
  ]);

  useEffect(() => {
    setFollowUpNotes(supportAction?.follow_up_notes || '');
  }, [supportAction?.id, supportAction?.updated_at, supportAction?.follow_up_notes]);

  const updateRecMutation = useUpdateRecommendationMutation(effectiveAlertId);
  const approveMutation = useApproveAlertMutation(effectiveAlertId);
  const dismissMutation = useDismissAlertMutation(effectiveAlertId);
  const syncActionMutation = useSyncSupportActionMutation(
    supportAction?.id,
    effectiveAlertId,
  );
  const retryActionMutation = useRetrySupportActionMutation(
    supportAction?.id,
    effectiveAlertId,
  );

  const isDecisionBusy =
    !isCoordinator ||
    updateRecMutation.isPending ||
    approveMutation.isPending ||
    dismissMutation.isPending;

  const isServiceNowBusy =
    !isCoordinator ||
    syncActionMutation.isPending ||
    retryActionMutation.isPending;

  const storedPriority = (alertDetail?.operational_priority || 'low').toLowerCase();
  const hasPriorityChange = Boolean(alertDetail && priorityDraft !== storedPriority);
  const hasRecTextChanges = Boolean(
    recommendation &&
      (suggestedDepartment !== recommendation.suggested_department ||
        recommendedActionText.trim() !== recommendation.recommended_support_action.trim() ||
        recommendationReason.trim() !== recommendation.reason_for_recommendation.trim()),
  );
  const hasUnsavedChanges = hasPriorityChange || hasRecTextChanges;

  // Combine genuine backend audit records (GET /api/alerts/{id}/activity) + timeline events
  const combinedHistory = useMemo(() => {
    const entries = [];
    const auditItems = activityQuery.data?.items || [];
    for (const log of auditItems) {
      let extraDetail = '';
      if (log.action === 'priority_overridden' && log.details) {
        const prev = log.details.previous_priority || 'unknown';
        const next = log.details.new_priority || 'unknown';
        const reasonText = log.details.reason ? ` — "${log.details.reason}"` : '';
        extraDetail = ` · ${prev} → ${next}${reasonText}`;
      }
      entries.push({
        key: `audit-${log.id}`,
        title: formatActivityLabel(log),
        subtitle: `Audit Log · by ${log.actor}${extraDetail}`,
        timestamp: log.created_at,
      });
    }

    const timeline = alertDetail?.relevant_activity_timeline || [];
    for (let i = 0; i < timeline.length; i += 1) {
      const ev = timeline[i];
      entries.push({
        key: `tl-${i}-${ev.timestamp || ''}`,
        title: ev.event || 'Observation recorded',
        subtitle: ev.source || 'Record evidence',
        timestamp: ev.timestamp,
      });
    }

    const noteParts = partitionCoordinatorNotes(alertDetail?.coordinator_notes || '');
    const hasRefreshLog = auditItems.some((l) => l.action === 'legacy_alert_refreshed');
    if (!hasRefreshLog && noteParts.systemAuditEntries.length > 0) {
      noteParts.systemAuditEntries.forEach((sysEv, idx) => {
        entries.push({
          key: `sys-note-${idx}`,
          title: sysEv.title,
          subtitle: `System maintenance · ${sysEv.summary}`,
          timestamp: alertDetail?.updated_at || alertDetail?.created_at,
        });
      });
    }

    return entries.sort((a, b) => {
      const ta = a.timestamp ? new Date(a.timestamp).getTime() : 0;
      const tb = b.timestamp ? new Date(b.timestamp).getTime() : 0;
      return tb - ta;
    });
  }, [activityQuery.data, alertDetail]);

  if (!selectedAlertId && !selectedActionId) {
    return (
      <section className="card workspace-detail-empty" aria-label="Record details placeholder">
        <FileText size={28} className="detail-empty-icon" aria-hidden="true" />
        <h2 className="detail-empty-title">Select a student</h2>
        <p className="detail-empty-text">
          Choose a record from the list to review support needs, recommendations and follow-up
          details.
        </p>
      </section>
    );
  }

  const isLoadingPrimary =
    (Boolean(selectedActionId) && actionQuery.isPending && !actionQuery.data) ||
    (Boolean(effectiveAlertId) && alertQuery.isPending && !alertDetail);

  if (isLoadingPrimary) {
    return (
      <section
        ref={detailScrollRef}
        className="card workspace-detail-panel"
        aria-busy="true"
        aria-label="Loading record details"
      >
        <div className="detail-loading-pad">
          <div className="skeleton-line" style={{ width: '40%', height: '22px' }} />
          <div className="skeleton-line" style={{ width: '70%' }} />
          <div className="skeleton-line" style={{ width: '90%', height: '90px' }} />
          <div className="skeleton-line" style={{ width: '85%', height: '140px' }} />
        </div>
      </section>
    );
  }

  const primaryError = alertQuery.error || (!effectiveAlertId ? actionQuery.error : null);
  if (primaryError && !alertDetail) {
    return (
      <section className="card workspace-detail-empty" role="alert">
        <AlertCircle size={26} className="detail-error-icon" aria-hidden="true" />
        <h2 className="detail-empty-title">Record unavailable</h2>
        <p className="detail-empty-text">
          {formatApiError(
            primaryError,
            'This alert or support action could not be found in the current workspace.',
          )}
        </p>
        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => {
              if (selectedActionId) actionQuery.refetch();
              if (effectiveAlertId) alertQuery.refetch();
            }}
          >
            Retry
          </button>
          <button type="button" className="btn btn-primary" onClick={onClearSelection}>
            Back to queue
          </button>
        </div>
      </section>
    );
  }

  if (!alertDetail) return null;

  const prio = storedPriority;
  const isPendingReview = alertDetail.human_review_status === 'pending_coordinator_review';
  const storedMode = recommendation?.llm_mode || alertDetail.ai_inference_mode;
  const inferenceInfo = getInferenceModeInfo(storedMode);
  const llmAuditDetails = inferenceInfo.isLlm
    ? activityQuery.data?.items?.find((ev) => ev.action === 'recommendation_llm_generated')
        ?.details || null
    : null;
  const resolvedModelName = llmAuditDetails?.model_name || inferenceInfo.modelName || null;
  const resolvedGeneratedAt = llmAuditDetails?.generated_at || recommendation?.updated_at;
  const signalInfo = getSignalSourceInfo(alertDetail.signal_source);
  const departmentSelectOptions = SUPPORT_DEPARTMENTS.includes(suggestedDepartment)
    ? SUPPORT_DEPARTMENTS
    : [suggestedDepartment, ...SUPPORT_DEPARTMENTS].filter(Boolean);

  // Key academic observation cards (never display unavailable metrics as zero)
  const consentGranted = studentDetail?.consent_engagement_tracking;
  const engHist = studentDetail?.engagement_history;
  const attendanceCur =
    consentGranted && typeof engHist?.attendance_rate_current === 'number'
      ? Math.round(engHist.attendance_rate_current * 100)
      : null;
  const attendanceBase =
    consentGranted && typeof engHist?.attendance_rate_4wk_avg === 'number'
      ? Math.round(engHist.attendance_rate_4wk_avg * 100)
      : null;
  const lmsCur =
    consentGranted && typeof engHist?.lms_logins_current_week === 'number'
      ? engHist.lms_logins_current_week
      : null;
  const lmsBase =
    consentGranted && typeof engHist?.lms_logins_4wk_avg === 'number'
      ? engHist.lms_logins_4wk_avg
      : null;

  const handleSaveChanges = async () => {
    setActionError('');
    setActionFeedback('');
    if (recommendedActionText.trim().length < 5) {
      setActionError('Recommended support action must be at least 5 characters.');
      return;
    }
    if (recommendationReason.trim().length < 5) {
      setActionError('Reason for recommendation must be at least 5 characters.');
      return;
    }
    if (hasPriorityChange && priorityReason.trim().length < 3) {
      setActionError('Document a brief reason (min 3 characters) when changing operational priority.');
      return;
    }

    const payload = {};
    if (hasRecTextChanges) {
      payload.suggested_department = suggestedDepartment;
      payload.recommended_support_action = recommendedActionText.trim();
      payload.reason_for_recommendation = recommendationReason.trim();
    }
    if (hasPriorityChange) {
      payload.operational_priority = priorityDraft;
      payload.priority_change_reason = priorityReason.trim();
    }

    try {
      await updateRecMutation.mutateAsync(payload);
      setActionFeedback('Coordinator updates saved. Ready for approval or dismissal.');
    } catch (err) {
      setActionError(formatApiError(err, 'Unable to save coordinator changes.'));
    }
  };

  const handleConfirmApprove = async () => {
    setActionError('');
    setActionFeedback('');
    try {
      const response = await approveMutation.mutateAsync({
        coordinator_notes: coordinatorNotes.trim() || undefined,
      });
      setApproveDialogOpen(false);
      if (response?.support_action?.sync_error) {
        setActionFeedback(
          'Alert approved by coordinator, but ServiceNow task creation reported an error. Use Retry Task Creation below.',
        );
      } else {
        setActionFeedback('Alert approved and ServiceNow support coordination task registered.');
      }
      onAfterDecision?.('approved', response);
    } catch (err) {
      setApproveDialogOpen(false);
      setActionError(formatApiError(err, 'Failed to approve alert.'));
    }
  };

  const handleConfirmDismiss = async () => {
    setActionError('');
    setActionFeedback('');
    if (dismissReason.trim().length < 3) return;
    try {
      const updated = await dismissMutation.mutateAsync({
        coordinator_notes: dismissReason.trim(),
      });
      setDismissDialogOpen(false);
      setActionFeedback('Alert dismissed with coordinator review notes.');
      onAfterDecision?.('dismissed', updated);
    } catch (err) {
      setDismissDialogOpen(false);
      setActionError(formatApiError(err, 'Failed to dismiss alert.'));
    }
  };

  const handleSyncServiceNow = async () => {
    setActionError('');
    setActionFeedback('');
    try {
      await syncActionMutation.mutateAsync({
        follow_up_notes: followUpNotes.trim() || undefined,
      });
      setActionFeedback('Support action synchronized with ServiceNow.');
    } catch (err) {
      setActionError(formatApiError(err, 'ServiceNow synchronization failed.'));
    }
  };

  const handleRetryServiceNow = async () => {
    setActionError('');
    setActionFeedback('');
    try {
      await retryActionMutation.mutateAsync();
      setActionFeedback('ServiceNow task creation retried successfully.');
    } catch (err) {
      setActionError(formatApiError(err, 'ServiceNow task creation retry failed.'));
    }
  };

  const snSourceInfo = supportAction ? getSupportActionSourceInfo(supportAction) : null;
  const isHistoricalSeed = supportAction?.mode === 'historical_seed';
  const needsRetry = Boolean(
    supportAction &&
      !isHistoricalSeed &&
      (!supportAction.servicenow_task_id ||
        supportAction.status === 'Failed' ||
        supportAction.sync_error),
  );
  const canSync = Boolean(
    supportAction &&
      !isHistoricalSeed &&
      supportAction.servicenow_task_id &&
      supportAction.status !== 'Failed',
  );

  const supportReqCount = studentDetail?.support_requests?.length ?? 0;
  const checkinCount = studentDetail?.observations?.length ?? 0;
  const rawRuleCount = alertDetail.triggered_rules?.length ?? 0;

  const needOverview = buildSupportNeedOverview({ alertDetail, studentDetail });
  const engagementSummary = buildAcademicEngagementSummary(studentDetail);
  const recDisplay = parseRecommendationDisplay(recommendation);
  const notePartitions = partitionCoordinatorNotes(alertDetail?.coordinator_notes || '');

  return (
    <section
      ref={detailScrollRef}
      className="card workspace-detail-panel"
      aria-label="Selected student record details"
    >
      {/* 1. Sticky Compact Student Identity & Review-Status Header */}
      <header className="detail-sticky-header">
        <div className="detail-sticky-row">
          <div className="detail-student-identity">
            <button
              type="button"
              className="btn btn-secondary mobile-back-inline"
              aria-label="Back to queue"
              onClick={onClearSelection}
            >
              <ArrowLeft size={15} aria-hidden="true" />
              <span>Back</span>
            </button>
            <span className="detail-avatar-compact" aria-hidden="true">
              {getStudentInitials(alertDetail.student_name)}
            </span>
            <div className="detail-identity-text">
              <div className="detail-name-row">
                <h1 className="detail-student-name-compact">{alertDetail.student_name}</h1>
                <span className="badge badge-synthetic" title="Exclusively synthetic student data.">
                  <ShieldCheck size={11} aria-hidden="true" />
                  Synthetic
                </span>
              </div>
              <div className="detail-student-meta">
                <span>{alertDetail.student_id}</span>
                <span>·</span>
                <span>{alertDetail.department}</span>
                {studentDetail?.year_of_study && (
                  <>
                    <span>·</span>
                    <span>{studentDetail.year_of_study}</span>
                  </>
                )}
                <span>·</span>
                <span>{alertDetail.alert_code}</span>
              </div>
            </div>
          </div>

          <div className="detail-header-badges">
            <span
              className={`priority-badge priority-${prio}`}
              title="Operational review urgency based on documented support requests and waiting periods — not a clinical or medical risk assessment."
            >
              {prio} priority
            </span>
            <span className={`review-status-pill review-${alertDetail.human_review_status}`}>
              {formatReviewStatus(alertDetail.human_review_status)}
            </span>
          </div>
        </div>
      </header>

      <div className="detail-body-stack">
        {(actionFeedback || actionError) && (
          <div
            className={actionError ? 'detail-banner detail-banner-error' : 'detail-banner detail-banner-success'}
            role={actionError ? 'alert' : 'status'}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              {actionError ? (
                <AlertCircle size={16} aria-hidden="true" />
              ) : (
                <CheckCircle2 size={16} aria-hidden="true" />
              )}
              <span>{actionError || actionFeedback}</span>
            </div>
          </div>
        )}

        {/* 2. Why the Student Needs Support */}
        <section className="detail-summary-band" aria-labelledby="issue-summary-heading">
          <div className="detail-summary-kicker">Why the student needs support</div>
          <div className="detail-summary-top">
            <h2 id="issue-summary-heading" className="detail-issue-heading">
              {formatIssueTitle(alertDetail)}
            </h2>
            <span className={`signal-pill signal-pill-${signalInfo.kind}`}>
              {signalInfo.label}
            </span>
          </div>

          <div className="detail-need-narrative">
            {needOverview.summarySentences.map((sentence, idx) => (
              <p key={idx} className="detail-alert-summary">
                {sentence}
              </p>
            ))}
          </div>

          {needOverview.supportingPoints.length > 0 && (
            <ul className="need-points-list" role="list">
              {needOverview.supportingPoints.map((pt, idx) => (
                <li key={idx}>{pt}</li>
              ))}
            </ul>
          )}

          {needOverview.studentQuote && (
            <blockquote className="student-quote-card">
              <div className="student-quote-header">
                <Quote size={14} aria-hidden="true" />
                <span>In the student&rsquo;s words</span>
                {needOverview.studentQuote.dateLabel && (
                  <span className="student-quote-date">
                    · {needOverview.studentQuote.dateLabel}
                  </span>
                )}
              </div>
              <p className="student-quote-text">“{needOverview.studentQuote.text}”</p>
            </blockquote>
          )}

          <div className="detail-timestamps">
            <span>
              <Clock size={14} aria-hidden="true" />
              Opened {formatDateTime(alertDetail.created_at)} ({formatRelativeTime(alertDetail.created_at)})
            </span>
            <span>Updated {formatDateTime(alertDetail.updated_at)}</span>
            {alertDetail.reviewed_at && (
              <span>Reviewed {formatDateTime(alertDetail.reviewed_at)}</span>
            )}
          </div>
        </section>

        {/* 3. Key Support Metrics */}
        <section aria-label="Key support metrics">
          {studentQuery.isPending && !studentDetail ? (
            <div className="detail-metrics-grid" aria-busy="true">
              {Array.from({ length: 4 }).map((_, i) => (
                <div key={i} className="metric-card">
                  <div className="skeleton-line" style={{ width: '60%' }} />
                  <div className="skeleton-line" style={{ width: '40%', height: '26px' }} />
                </div>
              ))}
            </div>
          ) : (
            <div className="detail-metrics-grid">
              <div className="metric-card">
                <span className="metric-label">Open requests</span>
                <span className="metric-value">
                  {studentDetail ? studentDetail.unresolved_requests_count : '—'}
                </span>
                <span className="metric-sub">
                  {studentDetail
                    ? `${studentDetail.previous_support_interactions} previous interactions`
                    : 'Loading history'}
                </span>
              </div>

              <div className="metric-card">
                <span className="metric-label">Longest wait</span>
                <span className="metric-value">
                  {studentDetail ? `${studentDetail.max_days_waiting} days` : '—'}
                </span>
                <span className="metric-sub">Across open student inquiries</span>
              </div>

              <div className="metric-card">
                <span className="metric-label">Course attendance</span>
                <span className="metric-value">
                  {consentGranted === false
                    ? 'Restricted'
                    : attendanceCur !== null
                      ? `${attendanceCur}%`
                      : '—'}
                </span>
                <span className="metric-sub">
                  {consentGranted === false
                    ? 'Consent not granted'
                    : attendanceBase !== null
                      ? `Recent 4-week average: ${attendanceBase}%`
                      : 'No baseline recorded'}
                </span>
              </div>

              <div className="metric-card">
                <span className="metric-label">Online course activity</span>
                <span className="metric-value">
                  {consentGranted === false
                    ? 'Restricted'
                    : lmsCur !== null
                      ? `${lmsCur}`
                      : '—'}
                </span>
                <span className="metric-sub">
                  {consentGranted === false
                    ? 'Consent not granted'
                    : lmsBase !== null
                      ? `Recent 4-week average: ${lmsBase} events`
                      : 'No baseline recorded'}
                </span>
              </div>
            </div>
          )}
        </section>

        {/* 4. Recommended Next Steps, Rationale, Resources & Things to Confirm */}
        <section className="detail-section detail-recommendation-card" aria-labelledby="rec-heading">
          <div className="section-heading-row">
            <div>
              <h3 id="rec-heading" className="section-title">
                Recommended next steps
              </h3>
              <p className="section-subtitle">
                Review the suggested outreach plan and confirm which department should respond
              </p>
            </div>
            <div className="provenance-group">
              <span
                className={`inference-pill inference-${inferenceInfo.kind}`}
                title={inferenceInfo.explanation}
              >
                <Sparkles size={13} aria-hidden="true" />
                {inferenceInfo.label}
              </span>
              {recommendation?.modified_by_coordinator && (
                <span className="provenance-pill provenance-modified">Edited by coordinator</span>
              )}
            </div>
          </div>

          {!recommendation ? (
            <div className="empty-subpanel">No suggested action attached to this record.</div>
          ) : (
            <div className="recommendation-box">
              <div className="rec-action-hero">
                <div className="rec-field-label">What to do next</div>
                <div className="rec-action-prose">
                  {recDisplay.actionSteps.length > 0 ? (
                    <ol className="rec-steps-list">
                      {recDisplay.actionSteps.map((step, idx) => (
                        <li key={idx}>{step}</li>
                      ))}
                    </ol>
                  ) : (
                    recDisplay.actionParagraphs.map((para, idx) => (
                      <p key={idx} className="rec-action-paragraph">
                        {para}
                      </p>
                    ))
                  )}
                </div>
              </div>

              <div className="rec-summary-grid">
                <div>
                  <div className="rec-field-label">Department that can help</div>
                  <div className="rec-field-value">{recommendation.suggested_department}</div>
                </div>
                <div>
                  <div className="rec-field-label">Review urgency</div>
                  <div className="rec-field-value" style={{ textTransform: 'capitalize' }}>
                    {alertDetail.operational_priority} priority
                  </div>
                </div>
              </div>

              {recDisplay.rationaleParagraphs.length > 0 && (
                <div className="rec-rationale-block">
                  <h4 className="rec-subblock-heading">Why this is recommended</h4>
                  <div className="rec-rationale-prose">
                    {recDisplay.rationaleParagraphs.map((para, idx) => (
                      <p key={idx} className="rec-field-paragraph">
                        {para}
                      </p>
                    ))}
                  </div>
                </div>
              )}

              {recDisplay.resources.length > 0 && (
                <div className="rec-resources-block">
                  <h4 className="rec-subblock-heading">Available university resources</h4>
                  <ul className="rag-list" role="list">
                    {recDisplay.resources.map((res) => (
                      <li key={res.key} className="rag-item">
                        <span className="rag-title">{res.title}</span>
                        {res.department && <span className="rag-dept">{res.department}</span>}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {recDisplay.limitationsText && (
                <div className="rec-limitations">
                  <strong>Important scope note:</strong> {recDisplay.limitationsText}
                </div>
              )}
            </div>
          )}

          {/* Things to Confirm */}
          <div className="decision-subsection" aria-labelledby="decision-heading">
            <h4 id="decision-heading" className="decision-subheading">
              {isPendingReview ? 'Things to confirm' : 'Coordinator decision'}
            </h4>

            {isPendingReview ? (
              <div className="decision-form">
                {!isCoordinator && (
                  <div className="empty-subpanel" role="status">
                    You are signed in with read-only access. Coordinator permission is required to
                    adjust plans or create support tasks.
                  </div>
                )}
                <div className="decision-grid-2">
                  <div className="form-group">
                    <label htmlFor={deptSelectId} className="form-label">
                      Assigned department
                    </label>
                    <select
                      id={deptSelectId}
                      className="form-control"
                      disabled={isDecisionBusy}
                      value={suggestedDepartment}
                      onChange={(e) => setSuggestedDepartment(e.target.value)}
                    >
                      {departmentSelectOptions.map((dept) => (
                        <option key={dept} value={dept}>
                          {dept}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div className="form-group">
                    <label htmlFor={prioritySelectId} className="form-label">
                      Priority level
                    </label>
                    <select
                      id={prioritySelectId}
                      className="form-control"
                      disabled={isDecisionBusy}
                      value={priorityDraft}
                      onChange={(e) => setPriorityDraft(e.target.value)}
                    >
                      {PRIORITY_OPTIONS.map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {opt.label}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                {hasPriorityChange && (
                  <div className="form-group priority-reason-box">
                    <label htmlFor={priorityReasonId} className="form-label">
                      Reason for changing priority (required, at least 3 characters)
                    </label>
                    <input
                      id={priorityReasonId}
                      type="text"
                      className="form-control"
                      disabled={isDecisionBusy}
                      placeholder={`Note why priority changed from "${storedPriority}" to "${priorityDraft}"…`}
                      value={priorityReason}
                      onChange={(e) => setPriorityReason(e.target.value)}
                    />
                  </div>
                )}

                <div className="form-group">
                  <label htmlFor={actionTextId} className="form-label">
                    Support outreach plan
                  </label>
                  <textarea
                    id={actionTextId}
                    rows={3}
                    className="form-control"
                    disabled={isDecisionBusy}
                    value={recommendedActionText}
                    onChange={(e) => setRecommendedActionText(e.target.value)}
                  />
                </div>

                <div className="form-group">
                  <label htmlFor={reasonTextId} className="form-label">
                    Supporting rationale
                  </label>
                  <textarea
                    id={reasonTextId}
                    rows={2}
                    className="form-control"
                    disabled={isDecisionBusy}
                    value={recommendationReason}
                    onChange={(e) => setRecommendationReason(e.target.value)}
                  />
                </div>

                <div className="form-group">
                  <label htmlFor={notesTextId} className="form-label">
                    Coordinator notes (optional)
                  </label>
                  <textarea
                    id={notesTextId}
                    rows={2}
                    className="form-control"
                    placeholder="Add context for the receiving team before approving, or explain if closing without outreach…"
                    disabled={isDecisionBusy}
                    value={coordinatorNotes}
                    onChange={(e) => setCoordinatorNotes(e.target.value)}
                  />
                </div>

                {hasUnsavedChanges && (
                  <div className="unsaved-warning" role="status">
                    Save your updates before approving so the receiving department receives the
                    revised plan and priority.
                  </div>
                )}
              </div>
            ) : (
              <div className="reviewed-summary-box">
                <div className="reviewed-summary-row">
                  <span>Decision:</span>
                  <span className={`review-status-pill review-${alertDetail.human_review_status}`}>
                    {formatReviewStatus(alertDetail.human_review_status)}
                  </span>
                </div>
                {alertDetail.reviewed_at && (
                  <div className="reviewed-summary-row">
                    <span>Reviewed on:</span>
                    <span>{formatDateTime(alertDetail.reviewed_at)}</span>
                  </div>
                )}
                {notePartitions.humanNotes ? (
                  <div style={{ marginTop: '6px' }}>
                    <div className="rec-field-label">Coordinator notes</div>
                    <p className="rec-field-paragraph">{notePartitions.humanNotes}</p>
                  </div>
                ) : (
                  notePartitions.systemAuditEntries.length > 0 && (
                    <div className="reviewed-summary-note">
                      No personal coordinator note recorded. Automated criteria refresh details are
                      available in Activity &amp; audit history below.
                    </div>
                  )
                )}
              </div>
            )}
          </div>
        </section>

        {/* 5. Academic Engagement (Factual Summary + Collapsible 8-Week Charts) */}
        <section className="detail-section" aria-labelledby="engagement-heading">
          <div className="section-heading-row">
            <div>
              <h3 id="engagement-heading" className="section-title">
                Academic engagement
              </h3>
              <p className="section-subtitle">
                Factual course participation comparisons only (not wellbeing or clinical judgments)
              </p>
            </div>
            <span className="provenance-pill provenance-facts">Course Records</span>
          </div>

          {studentQuery.isPending && !studentDetail ? (
            <div className="skeleton-line" style={{ width: '100%', height: '84px' }} />
          ) : studentQuery.isError && !studentDetail ? (
            <div className="empty-subpanel" role="alert">
              Unable to load academic engagement records: {formatApiError(studentQuery.error)}{' '}
              <button
                type="button"
                className="inline-link-btn"
                onClick={() => studentQuery.refetch()}
              >
                Retry
              </button>
            </div>
          ) : engagementSummary.consentRestricted ? (
            <div className="empty-subpanel">
              {engagementSummary.observationsHeadline}
            </div>
          ) : (
            <>
              <div className="engagement-interpretation-box">
                <ul className="engagement-bullets">
                  {engagementSummary.attendanceStatement && (
                    <li>{engagementSummary.attendanceStatement}</li>
                  )}
                  {engagementSummary.lmsStatement && <li>{engagementSummary.lmsStatement}</li>}
                  {engagementSummary.assignmentStatement && (
                    <li>{engagementSummary.assignmentStatement}</li>
                  )}
                </ul>
                {engagementSummary.completenessNote && (
                  <p className="engagement-completeness-note">
                    {engagementSummary.completenessNote}
                  </p>
                )}
              </div>

              <details className="disclosure-item">
                <summary className="disclosure-summary">
                  <span>
                    Academic activity trends ({engagementSummary.observedWeeks}/
                    {engagementSummary.totalWeeks || 8} weeks recorded)
                  </span>
                </summary>
                <div className="disclosure-content">
                  <EngagementCharts student={studentDetail} />
                </div>
              </details>
            </>
          )}
        </section>

        {/* 6. Support Coordination (Rendered whenever a support task exists) */}
        {supportAction && (
          <section className="detail-section" aria-labelledby="servicenow-heading">
            <div className="section-heading-row">
              <div>
                <h3 id="servicenow-heading" className="section-title">
                  Support coordination
                </h3>
                <p className="section-subtitle">
                  Department handoff status, task reference, and follow-up updates
                </p>
              </div>
              {snSourceInfo && (
                <span
                  className={isHistoricalSeed ? 'source-pill-seeded' : 'source-pill-servicenow'}
                  title={snSourceInfo.detail}
                >
                  {snSourceInfo.label}
                </span>
              )}
            </div>

            {supportAction.sync_error && (
              <div className="detail-banner detail-banner-error" style={{ margin: 0 }} role="alert">
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <AlertCircle size={16} aria-hidden="true" />
                  <span>Unable to complete ServiceNow update. Open Technical details below to inspect or retry.</span>
                </div>
              </div>
            )}

            <div className="sn-details-grid">
              <div className="sn-detail-cell">
                <span className="rec-field-label">Assigned department</span>
                <span className="rec-field-value">{supportAction.assigned_department}</span>
              </div>
              <div className="sn-detail-cell">
                <span className="rec-field-label">Current support status</span>
                <span
                  className={`action-status-pill action-status-${supportAction.status.toLowerCase().replace(/\s+/g, '-')}`}
                >
                  {supportAction.status}
                </span>
              </div>
              <div className="sn-detail-cell">
                <span className="rec-field-label">Task reference</span>
                <span className="rec-field-value">
                  {isHistoricalSeed
                    ? 'Historical record (no live task)'
                    : supportAction.servicenow_task_id
                      ? supportAction.simulated
                        ? `${supportAction.servicenow_task_id} (simulated)`
                        : supportAction.servicenow_task_id
                      : 'Not yet assigned'}
                </span>
              </div>
              <div className="sn-detail-cell">
                <span className="rec-field-label">Last update</span>
                <span className="rec-field-value" style={{ fontSize: 'var(--text-xs)' }}>
                  {formatDateTime(supportAction.updated_at)}
                </span>
              </div>
            </div>

            {isHistoricalSeed ? (
              <div className="empty-subpanel">
                This is a historical baseline record from the sample dataset, not a live ServiceNow
                ticket. Task synchronization controls are unavailable.
              </div>
            ) : (
              <div className="sn-controls-box">
                {supportAction.simulated && (
                  <div className="empty-subpanel">
                    Sandbox simulation mode: this task simulates ServiceNow coordination locally and
                    does not send an external ServiceNow ticket.
                  </div>
                )}
                {!isCoordinator && (
                  <div className="empty-subpanel" role="status">
                    Read-only access: Coordinator permission is required to synchronize or retry
                    support tasks.
                  </div>
                )}
                <div className="form-group">
                  <label htmlFor={followUpTextId} className="form-label">
                    Follow-up notes
                  </label>
                  <textarea
                    id={followUpTextId}
                    rows={2}
                    className="form-control"
                    disabled={isServiceNowBusy}
                    placeholder="Add progress updates or follow-up notes for the assigned department…"
                    value={followUpNotes}
                    onChange={(e) => setFollowUpNotes(e.target.value)}
                  />
                </div>

                <div className="sn-controls-actions">
                  {needsRetry && (
                    <button
                      type="button"
                      className="btn btn-primary"
                      disabled={isServiceNowBusy}
                      onClick={handleRetryServiceNow}
                    >
                      <RotateCcw size={15} aria-hidden="true" />
                      <span>
                        {retryActionMutation.isPending ? 'Retrying…' : 'Retry task creation'}
                      </span>
                    </button>
                  )}

                  {canSync && (
                    <button
                      type="button"
                      className="btn btn-secondary"
                      disabled={isServiceNowBusy}
                      onClick={handleSyncServiceNow}
                    >
                      <RefreshCw size={15} aria-hidden="true" />
                      <span>
                        {syncActionMutation.isPending
                          ? 'Synchronizing…'
                          : 'Synchronize support status'}
                      </span>
                    </button>
                  )}
                </div>
              </div>
            )}
          </section>
        )}

        {/* 7. Progressive Disclosure: AI Transparency, Audit History & Technical Details */}
        <section className="disclosure-group" aria-label="Additional background, transparency, and technical details">
          {recommendation && (
            <details className="disclosure-item">
              <summary className="disclosure-summary">
                <span>AI transparency &amp; original recommendation ({inferenceInfo.label})</span>
              </summary>
              <div className="disclosure-content">
                <div className="provenance-disclosure-banner">
                  <div>
                    <strong>Source:</strong> {inferenceInfo.explanation}
                  </div>
                  <div className="provenance-meta-line">
                    <span>
                      Stored mode: <code>{inferenceInfo.rawMode}</code>
                    </span>
                    {resolvedModelName && (
                      <span>
                        Model: <code>{resolvedModelName}</code>
                      </span>
                    )}
                    <span>
                      {inferenceInfo.isLlm && llmAuditDetails?.generated_at ? 'Generated: ' : 'Updated: '}
                      {formatDateTime(resolvedGeneratedAt)}
                    </span>
                  </div>
                </div>

                <div className="subblock">
                  <h4 className="subblock-title">Complete original action text</h4>
                  <p className="rec-field-paragraph">{recommendation.recommended_support_action}</p>
                </div>

                <div className="subblock">
                  <h4 className="subblock-title">Complete original rationale</h4>
                  <p className="rec-field-paragraph">{recommendation.reason_for_recommendation}</p>
                </div>

                <div className="subblock">
                  <h4 className="subblock-title">Full limitations &amp; safeguards</h4>
                  <p className="rec-field-paragraph">{recommendation.relevant_limitations}</p>
                </div>

                {recommendation.supporting_resource_references?.length > 0 && (
                  <div className="subblock">
                    <h4 className="subblock-title">Retrieved knowledge-base references</h4>
                    <ul className="rag-list" role="list">
                      {recommendation.supporting_resource_references.map((ref, idx) => (
                        <li key={ref.resource_id || idx} className="rag-item rag-item-technical">
                          <span className="rag-id">{ref.resource_id}</span>
                          <span className="rag-title">{ref.title}</span>
                          <span className="rag-dept">{ref.department}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            </details>
          )}

          <details className="disclosure-item">
            <summary className="disclosure-summary">
              <span>
                Student support requests &amp; check-ins ({supportReqCount} requests ·{' '}
                {checkinCount} check-ins)
              </span>
            </summary>
            <div className="disclosure-content">
              <div className="subblock">
                <h4 className="subblock-title">Support requests</h4>
                {supportReqCount === 0 ? (
                  <div className="empty-subpanel">
                    No support requests submitted by this student.
                  </div>
                ) : (
                  <ul className="compact-evidence-list" role="list">
                    {studentDetail.support_requests.map((req) => (
                      <li key={req.id} className="compact-evidence-item">
                        <div className="compact-evidence-top">
                          <span className="compact-evidence-main">
                            {req.category} ({req.request_id})
                          </span>
                          <span className={`req-status-pill req-${req.status}`}>
                            {req.status.replace(/_/g, ' ')}
                          </span>
                        </div>
                        <div className="compact-evidence-sub">
                          <span>{req.department}</span>
                          <span>·</span>
                          <span>Waiting {req.days_waiting} days</span>
                          <span>·</span>
                          <span>Opened {formatDateTime(req.created_at)}</span>
                          {req.resolved_at && (
                            <>
                              <span>·</span>
                              <span>Resolved {formatDateTime(req.resolved_at)}</span>
                            </>
                          )}
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <div className="subblock">
                <h4 className="subblock-title">Voluntary check-ins &amp; reported needs</h4>
                {checkinCount === 0 ? (
                  <div className="empty-subpanel">
                    {alertDetail.student_reported_facts?.latest_feedback_text ? (
                      <p style={{ margin: 0 }}>
                        “{alertDetail.student_reported_facts.latest_feedback_text}”
                      </p>
                    ) : (
                      'No voluntary check-in feedback recorded.'
                    )}
                  </div>
                ) : (
                  <ul className="compact-evidence-list" role="list">
                    {studentDetail.observations.map((obs) => (
                      <li key={obs.id} className="compact-evidence-item">
                        <div className="compact-evidence-top">
                          <span className="compact-evidence-main">Student check-in</span>
                          <span className="evidence-item-meta">{formatDateTime(obs.observed_at)}</span>
                        </div>
                        {obs.feedback_text ? (
                          <p className="evidence-quote">“{obs.feedback_text}”</p>
                        ) : (
                          <p className="evidence-item-meta" style={{ margin: '4px 0 0' }}>
                            No free-text feedback submitted.
                          </p>
                        )}
                        {(obs.self_reported_academic_difficulties?.length > 0 ||
                          obs.explicit_assistance_requested) && (
                          <div className="obs-tags-row">
                            {obs.self_reported_academic_difficulties?.map((diff) => (
                              <span key={diff} className="obs-chip">
                                Difficulty: {diff}
                              </span>
                            ))}
                            {obs.explicit_assistance_requested && (
                              <span className="obs-chip obs-chip-teal">
                                Requested: {obs.requested_assistance_type || 'Academic Support'}
                              </span>
                            )}
                          </div>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          </details>

          <details className="disclosure-item">
            <summary className="disclosure-summary">
              <span>
                Activity &amp; audit history ({combinedHistory.length} events)
              </span>
            </summary>
            <div className="disclosure-content">
              {activityQuery.isPending && !activityQuery.data ? (
                <div className="skeleton-line" style={{ width: '75%', height: '48px' }} />
              ) : activityQuery.isError && !activityQuery.data ? (
                <div className="empty-subpanel" role="alert">
                  Unable to load record audit log: {formatApiError(activityQuery.error)}{' '}
                  <button
                    type="button"
                    className="inline-link-btn"
                    onClick={() => activityQuery.refetch()}
                  >
                    Retry
                  </button>
                </div>
              ) : combinedHistory.length === 0 ? (
                <div className="empty-subpanel">No activity events recorded for this alert.</div>
              ) : (
                <>
                  <ul className="history-list" role="list">
                    {combinedHistory.map((item) => (
                      <li key={item.key} className="history-item">
                        <div>
                          <div className="history-title">{item.title}</div>
                          <div className="history-sub">{item.subtitle}</div>
                        </div>
                        <span className="history-time" title={formatDateTime(item.timestamp)}>
                          {formatDateTime(item.timestamp)}
                        </span>
                      </li>
                    ))}
                  </ul>
                  {activityQuery.data &&
                    activityQuery.data.total > activityQuery.data.items.length && (
                      <button
                        type="button"
                        className="btn btn-secondary"
                        onClick={() => setActivityLimit((n) => n + 25)}
                      >
                        <Activity size={14} aria-hidden="true" />
                        <span>
                          Load more audit events ({activityQuery.data.total - activityQuery.data.items.length}{' '}
                          remaining)
                        </span>
                      </button>
                    )}
                </>
              )}
            </div>
          </details>

          <details className="disclosure-item">
            <summary className="disclosure-summary">
              <span>Technical details &amp; system diagnostics</span>
            </summary>
            <div className="disclosure-content">
              {supportAction && (
                <div className="subblock">
                  <h4 className="subblock-title">Integration &amp; synchronization details</h4>
                  <div className="sn-details-grid">
                    <div className="sn-detail-cell">
                      <span className="rec-field-label">Record mode</span>
                      <span className="rec-field-value">
                        {isHistoricalSeed
                          ? 'historical_seed'
                          : supportAction.simulated
                            ? 'simulated_mock'
                            : 'live_servicenow'}
                      </span>
                    </div>
                    <div className="sn-detail-cell">
                      <span className="rec-field-label">Retry count</span>
                      <span className="rec-field-value">{supportAction.retry_count}</span>
                    </div>
                    <div className="sn-detail-cell">
                      <span className="rec-field-label">Task record ID</span>
                      <span className="rec-field-value" style={{ fontSize: 'var(--text-xs)' }}>
                        {supportAction.id}
                      </span>
                    </div>
                    <div className="sn-detail-cell">
                      <span className="rec-field-label">Created</span>
                      <span className="rec-field-value" style={{ fontSize: 'var(--text-xs)' }}>
                        {formatDateTime(supportAction.created_at)}
                      </span>
                    </div>
                  </div>
                  {supportAction.sync_error && (
                    <div className="empty-subpanel" role="alert" style={{ marginTop: 'var(--space-2)' }}>
                      <strong>Synchronization diagnostic:</strong> {supportAction.sync_error}
                    </div>
                  )}
                </div>
              )}

              {notePartitions.systemAuditEntries.length > 0 && (
                <div className="subblock">
                  <h4 className="subblock-title">Automated evidence reconciliation notes</h4>
                  <ul className="evidence-list" role="list">
                    {notePartitions.systemAuditEntries.map((entry, idx) => (
                      <li key={idx} className="evidence-item">
                        <div className="evidence-item-title">{entry.title}</div>
                        <p className="evidence-item-reason">{entry.rawText}</p>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              <div className="subblock">
                <h4 className="subblock-title">Rule-engine specifications ({rawRuleCount} triggered)</h4>
                {rawRuleCount === 0 ? (
                  <div className="empty-subpanel">
                    No active rule triggers recorded (consent or evidence may be restricted).
                  </div>
                ) : (
                  <ul className="evidence-list" role="list">
                    {alertDetail.triggered_rules.map((rule, idx) => (
                      <li key={`${rule.rule_id || 'rule'}-${idx}`} className="evidence-item">
                        <div className="evidence-item-head">
                          <span className="evidence-item-title">{formatRuleLabel(rule.rule_id)}</span>
                          <span className="evidence-rule-code">{rule.rule_id}</span>
                        </div>
                        <p className="evidence-item-reason">{rule.reason}</p>
                        {Array.isArray(rule.supporting_observations) &&
                          rule.supporting_observations.length > 0 && (
                            <ul className="evidence-bullets">
                              {rule.supporting_observations.map((obs, obsIdx) => (
                                <li key={obsIdx}>{obs}</li>
                              ))}
                            </ul>
                          )}
                        {Array.isArray(rule.timestamps) && rule.timestamps.length > 0 && (
                          <div className="evidence-item-meta">
                            Timestamps:{' '}
                            {rule.timestamps.map((ts) => formatDateTime(ts)).join(', ')}
                          </div>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              {alertDetail.ml_demonstration_results &&
                Object.keys(alertDetail.ml_demonstration_results).length > 0 && (
                  <div className="ml-context-box">
                    <div className="ml-context-head">
                      <span className="ml-context-title">
                        <Cpu size={14} aria-hidden="true" />
                        Operational anomaly demonstration (
                        {alertDetail.ml_demonstration_results.model_name || 'IsolationForest'})
                      </span>
                      <span className="provenance-pill">Illustrative Operational Context</span>
                    </div>
                    <p className="ml-context-body">
                      Status:{' '}
                      <strong>
                        {alertDetail.ml_demonstration_results.is_operational_anomaly
                          ? 'Differs from synthetic cohort operational baseline'
                          : 'Within synthetic cohort operational baseline'}
                      </strong>
                      {typeof alertDetail.ml_demonstration_results.anomaly_score === 'number' &&
                        ` (score: ${alertDetail.ml_demonstration_results.anomaly_score})`}
                      .{' '}
                      {alertDetail.ml_demonstration_results.disclaimer ||
                        'ML anomaly detection is an illustrative operational signal only and does not diagnose wellbeing or assign psychological risk.'}
                    </p>
                  </div>
                )}
            </div>
          </details>
        </section>
      </div>

      {/* Sticky Coordinator Decision Toolbar for Pending Alerts */}
      {isPendingReview && (
        <div className="detail-decision-toolbar" role="region" aria-label="Coordinator actions">
          <button
            type="button"
            className="btn btn-secondary"
            disabled={!hasUnsavedChanges || isDecisionBusy}
            onClick={handleSaveChanges}
          >
            <Save size={15} aria-hidden="true" />
            <span>{updateRecMutation.isPending ? 'Saving…' : 'Save changes'}</span>
          </button>

          <div className="decision-primary-group">
            <button
              type="button"
              className="btn btn-danger-outline"
              disabled={isDecisionBusy}
              onClick={() => {
                setDismissReason(coordinatorNotes.trim());
                setDismissDialogOpen(true);
              }}
            >
              <XCircle size={15} aria-hidden="true" />
              <span>Close without outreach</span>
            </button>

            <button
              type="button"
              className="btn btn-primary"
              disabled={isDecisionBusy || hasUnsavedChanges}
              onClick={() => setApproveDialogOpen(true)}
            >
              <ClipboardCheck size={15} aria-hidden="true" />
              <span>Approve &amp; arrange support</span>
            </button>
          </div>
        </div>
      )}

      {/* Confirmation Dialog: Approve & Arrange Support */}
      <DecisionDialog
        open={approveDialogOpen}
        title="Confirm support outreach"
        confirmLabel={approveMutation.isPending ? 'Arranging support…' : 'Approve & arrange support'}
        confirmVariant="primary"
        busy={approveMutation.isPending}
        onCancel={() => setApproveDialogOpen(false)}
        onConfirm={handleConfirmApprove}
      >
        <p style={{ marginTop: 0 }}>
          Approving arranges a support referral to{' '}
          <strong>{suggestedDepartment}</strong> at{' '}
          <strong>{alertDetail.operational_priority} priority</strong> for{' '}
          <strong>
            {alertDetail.student_name} ({alertDetail.student_id})
          </strong>
          .
        </p>
        <p className="dialog-safeguard-note">
          This authorizes university student support follow-up and does not confirm any clinical or
          medical diagnosis.
        </p>
      </DecisionDialog>

      {/* Confirmation Dialog: Close Without Outreach */}
      <DecisionDialog
        open={dismissDialogOpen}
        title="Close review without outreach"
        confirmLabel={dismissMutation.isPending ? 'Closing…' : 'Confirm closure'}
        confirmVariant="danger"
        busy={dismissMutation.isPending}
        confirmDisabled={dismissReason.trim().length < 3}
        onCancel={() => setDismissDialogOpen(false)}
        onConfirm={handleConfirmDismiss}
      >
        <p style={{ marginTop: 0 }}>
          Closing review <strong>{alertDetail.alert_code}</strong> marks it as reviewed for{' '}
          <strong>{alertDetail.student_name}</strong> without creating a ServiceNow task.
        </p>
        <div className="form-group" style={{ marginTop: 'var(--space-3)' }}>
          <label htmlFor={dismissReasonId} className="form-label">
            Reason for closing (required, at least 3 characters)
          </label>
          <textarea
            id={dismissReasonId}
            rows={3}
            className="form-control"
            disabled={dismissMutation.isPending}
            placeholder="Note why no outreach is needed (for example, temporary fluctuation resolved or inquiry handled)…"
            value={dismissReason}
            onChange={(e) => setDismissReason(e.target.value)}
          />
        </div>
      </DecisionDialog>
    </section>
  );
}
