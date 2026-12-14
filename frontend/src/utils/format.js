const PRIORITY_ORDER = {
  high: 0,
  medium: 1,
  low: 2,
  none: 3,
};

const dateTimeFormatter = new Intl.DateTimeFormat(undefined, {
  month: 'short',
  day: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
});

const relativeFormatter = new Intl.RelativeTimeFormat(undefined, {
  numeric: 'auto',
});

export function formatDateTime(isoString) {
  if (!isoString) return '—';
  const dt = new Date(isoString);
  if (Number.isNaN(dt.getTime())) return '—';
  return dateTimeFormatter.format(dt);
}

export function formatRelativeTime(isoString) {
  if (!isoString) return '—';
  const dt = new Date(isoString);
  if (Number.isNaN(dt.getTime())) return '—';

  const diffSeconds = Math.round((dt.getTime() - Date.now()) / 1000);
  const absSeconds = Math.abs(diffSeconds);

  if (absSeconds < 60) return 'Just now';
  if (absSeconds < 3600) return relativeFormatter.format(Math.round(diffSeconds / 60), 'minute');
  if (absSeconds < 86400) return relativeFormatter.format(Math.round(diffSeconds / 3600), 'hour');
  return relativeFormatter.format(Math.round(diffSeconds / 86400), 'day');
}

export function getStudentInitials(name) {
  if (!name || typeof name !== 'string') return 'ST';
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return 'ST';
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0] || ''}${parts[parts.length - 1][0] || ''}`.toUpperCase();
}

export function sortPendingAlertsByPriorityAndWait(alerts = []) {
  return [...alerts].sort((a, b) => {
    const pA = PRIORITY_ORDER[a?.operational_priority?.toLowerCase()] ?? 4;
    const pB = PRIORITY_ORDER[b?.operational_priority?.toLowerCase()] ?? 4;
    if (pA !== pB) return pA - pB;

    const tA = a?.created_at ? new Date(a.created_at).getTime() : Number.MAX_SAFE_INTEGER;
    const tB = b?.created_at ? new Date(b.created_at).getTime() : Number.MAX_SAFE_INTEGER;
    return tA - tB;
  });
}

/**
 * Strip raw rule-engine thresholds and awkward technical punctuation while
 * preserving exact factual meaning for queue and overview cards.
 */
export function formatObservationSummary(summary) {
  if (!summary || typeof summary !== 'string') {
    return 'Support observation awaiting coordinator review.';
  }

  const cleaned = summary
    .replace(/\s*\(threshold\s*[^)]*\)/gi, '')
    .replace(/\bRULE_[A-Z0-9_]+\b/g, (m) => formatRuleLabel(m))
    .replace(/\b1\s+([^.;()]+?)\(s\)/gi, '1 $1')
    .replace(/\(s\)/gi, 's')
    .replace(/\bStudent submitted\b/gi, 'Submitted')
    .replace(/\bStudent has\b/gi, 'Has')
    .replace(/\.\s*;\s*/g, '. ')
    .replace(/\s*;\s*/g, '. ')
    .replace(/\.\s*\./g, '.')
    .replace(/\s{2,}/g, ' ')
    .trim();

  return cleaned || 'Support observation awaiting coordinator review.';
}

/**
 * Present a clear human-readable issue title without duplicating student
 * name/department or inferring unsupported clinical/signal categories.
 */
export function formatIssueTitle(alert) {
  const rawTitle = (alert?.alert_title || '').trim();
  const isGenericTemplate = /^Early Support (Needed|Review):/i.test(rawTitle);

  if (rawTitle && !isGenericTemplate) {
    return rawTitle;
  }

  const summary = (alert?.concise_summary || '').toLowerCase();
  if (summary.includes('waiting') && summary.includes('unresolved support request')) {
    return 'Unresolved support request awaiting response';
  }
  if (summary.includes('submitted') && summary.includes('unresolved support request')) {
    return 'Multiple unresolved support requests';
  }
  if (summary.includes('academic engagement') && summary.includes('baseline')) {
    return 'Sustained change in academic engagement';
  }
  if (summary.includes('academic difficult')) {
    return 'Reported academic difficulties';
  }
  if (summary.includes('unresolved support request')) {
    return 'Unresolved support request';
  }

  return 'Student support review';
}

export function getSignalSourceInfo(signalSource) {
  switch (signalSource) {
    case 'support_request':
      return {
        kind: 'support_request',
        label: 'Support inquiry',
      };
    case 'engagement_observation':
      return {
        kind: 'engagement_observation',
        label: 'Course activity trend',
      };
    case 'mixed':
      return {
        kind: 'mixed',
        label: 'Inquiry & course activity',
      };
    default:
      return {
        kind: 'unclassified',
        label: 'Support observation',
      };
  }
}

export function getSupportActionSourceInfo(action) {
  if (action?.mode === 'historical_seed') {
    return {
      kind: 'historical_seed',
      label: 'Historical record',
      detail: 'Sample baseline history only (not connected to live ServiceNow).',
    };
  }
  if (action?.mode === 'live' && action?.servicenow_task_id) {
    return {
      kind: 'live',
      label: `ServiceNow · ${action.servicenow_task_id}`,
      detail: 'Live ServiceNow support task',
    };
  }
  if (action?.servicenow_task_id) {
    return {
      kind: 'mock',
      label: `Simulated task · ${action.servicenow_task_id}`,
      detail: 'Simulated ServiceNow sandbox task (not a live ServiceNow ticket).',
    };
  }
  return {
    kind: 'pending',
    label: action?.sync_error ? 'Sync issue' : 'Pending task reference',
    detail: action?.sync_error || 'Waiting for task reference from ServiceNow.',
  };
}

export function formatRuleLabel(ruleId) {
  const labels = {
    RULE_REPEATED_REQUESTS: 'Multiple requests for help',
    RULE_UNRESOLVED_REQUESTS: 'Open unresolved support requests',
    RULE_ASSISTANCE_DELAY: 'Long wait for support response',
    RULE_EXPLICIT_ACADEMIC_DIFFICULTY: 'Student-reported academic difficulty',
    RULE_CONSENT_ENGAGEMENT_CHANGE: 'Sustained drop in course activity',
    RULE_HISTORICAL_RESOLVED_NEED: 'Previously resolved support record',
  };
  return labels[ruleId] || (ruleId || 'Support observation').replace(/_/g, ' ');
}

export function formatReviewStatus(status) {
  const map = {
    pending_coordinator_review: 'Needs review',
    approved: 'Support approved',
    dismissed: 'Closed without outreach',
    superseded: 'Replaced by newer review',
  };
  return map[status] || status || 'Unknown';
}

export function getInferenceModeInfo(mode) {
  const raw = (mode || '').trim();
  const lower = raw.toLowerCase();

  if (lower === 'nvidia_nim' || lower.startsWith('nvidia/')) {
    return {
      kind: 'llm',
      isLlm: true,
      label: 'AI-assisted · NVIDIA Nemotron',
      modelName: lower.startsWith('nvidia/') ? raw : null,
      explanation:
        'Drafted using cloud-hosted NVIDIA Nemotron and grounded in university support guides.',
      rawMode: raw,
    };
  }

  if (
    lower === 'historical_seed' ||
    lower === 'refined_rule_seed' ||
    lower === 'refined_rule_refresh' ||
    lower === 'deterministic_seed'
  ) {
    return {
      kind: 'seeded',
      isLlm: false,
      label: 'Standard guidance',
      modelName: null,
      explanation:
        'Matched using standard coordination templates and university support guides (not generated by an AI language model).',
      rawMode: raw,
    };
  }

  if (
    lower === 'deterministic_fallback' ||
    lower === 'no_resource_fallback' ||
    lower === 'missing_api_key' ||
    lower === 'fallback_due_to_validation' ||
    lower.startsWith('fallback_due_to_error')
  ) {
    return {
      kind: 'fallback',
      isLlm: false,
      label: 'Fallback guidance',
      modelName: null,
      explanation:
        'Generated using fallback coordination templates because live AI synthesis was unavailable or blocked by safety checks.',
      rawMode: raw,
    };
  }

  return {
    kind: 'unverified',
    isLlm: false,
    label: 'Unverified source',
    modelName: null,
    explanation: raw
      ? `Stored source identifier '${raw}' is not a recognized NVIDIA Nemotron or template mode.`
      : 'No recommendation source metadata is stored on this record.',
    rawMode: raw || 'unknown',
  };
}

export function formatActivityLabel(item) {
  const actionMap = {
    alert_generated: 'Support review opened',
    alert_approved: 'Support approved',
    alert_dismissed: 'Review closed without task',
    priority_overridden: 'Support priority updated',
    recommendation_modified: 'Next steps updated',
    recommendation_llm_generated: 'Recommendation generated',
    servicenow_task_created: 'Task assigned',
    servicenow_task_synced: 'Support status updated',
    servicenow_task_failed: 'Support task creation failed',
    legacy_alert_refreshed: 'Support criteria refreshed',
    legacy_alert_reconciled: 'Record reviewed and reconciled',
    coordinator_logged_in: 'Coordinator signed in',
    coordinator_logged_out: 'Coordinator signed out',
    dataset_enriched: 'Sample cohort updated',
    cohort_seeded: 'Sample cohort initialized',
  };

  return actionMap[item?.action] || (item?.action || 'Activity recorded').replace(/_/g, ' ');
}
