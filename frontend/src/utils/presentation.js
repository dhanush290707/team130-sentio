import {
  formatDateTime,
  formatObservationSummary,
  formatRuleLabel,
} from './format.js';

export const KB_RESOURCES = {
  'KB-RES-001': {
    title: 'Central Academic Advising & Extension Coordination',
    department: 'Academic Advising',
  },
  'KB-RES-002': {
    title: 'Peer Mentoring & Quantitative Tutoring Center',
    department: 'Peer Mentoring & Tutoring',
  },
  'KB-RES-003': {
    title: 'Student Wellbeing & Early Outreach Desk',
    department: 'Student Wellbeing',
  },
  'KB-RES-004': {
    title: 'Emergency Student Bursary & Financial Aid Office',
    department: 'Financial Aid',
  },
  'KB-RES-005': {
    title: 'Accessibility & Exam Accommodations Office',
    department: 'Accessibility Services',
  },
  'KB-RES-006': {
    title: 'University Multi-Department Support Routing Policy',
    department: 'Student Wellbeing',
  },
  'KB-RES-007': {
    title: 'Consent-Based Academic Engagement Review Procedure',
    department: 'Academic Advising',
  },
};

const SMALL_NUMBER_WORDS = {
  0: 'zero',
  1: 'one',
  2: 'two',
  3: 'three',
  4: 'four',
  5: 'five',
  6: 'six',
  7: 'seven',
  8: 'eight',
  9: 'nine',
  10: 'ten',
};

function formatSmallCount(count) {
  const n = Number(count);
  if (!Number.isFinite(n)) return '0';
  return SMALL_NUMBER_WORDS[n] || String(n);
}

export function resolveResourceTitle(resourceId, resourceRefs = [], fallbackTitle = '') {
  if (fallbackTitle && fallbackTitle.trim()) return fallbackTitle.trim();
  const match = (resourceRefs || []).find((r) => r?.resource_id === resourceId);
  if (match?.title) return match.title;
  if (resourceId && KB_RESOURCES[resourceId]) return KB_RESOURCES[resourceId].title;
  return 'University Support Service';
}

/**
 * Translate raw rule IDs, knowledge-base codes (KB-RES-XXX), and awkward
 * machine punctuation into natural coordinator-readable text without changing meaning.
 */
export function humanizeTechnicalText(text, resourceRefs = []) {
  if (!text || typeof text !== 'string') return '';

  const refMap = { ...KB_RESOURCES };
  for (const ref of resourceRefs || []) {
    if (ref?.resource_id && ref?.title) {
      refMap[ref.resource_id] = {
        title: ref.title,
        department: ref.department || '',
      };
    }
  }

  let out = text.trim();

  // If the text already names a resource followed by "(KB-RES-00X)", drop the parenthetical code.
  for (const [code, info] of Object.entries(refMap)) {
    const escapedTitle = info.title.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const redundantPattern = new RegExp(`${escapedTitle}\\s*\\(${code}\\)`, 'gi');
    out = out.replace(redundantPattern, info.title);
  }

  // Replace remaining "(KB-RES-00X)" or standalone "KB-RES-00X" with the human-readable title.
  out = out.replace(/\((KB-RES-\d+)\)/gi, (_, code) => {
    const key = code.toUpperCase();
    return refMap[key]?.title ? `(${refMap[key].title})` : '';
  });
  out = out.replace(/\b(KB-RES-\d+)\b/gi, (_, code) => {
    const key = code.toUpperCase();
    return refMap[key]?.title || 'University Support Resource';
  });

  // Replace any raw internal rule IDs cleanly.
  out = out.replace(/\b(RULE_[A-Z0-9_]+)\b/g, (_, ruleId) => formatRuleLabel(ruleId));

  // Normalize machine phrasing and grammar.
  out = out
    .replace(/\s*\(threshold\s*[^)]*\)/gi, '')
    .replace(/\b1\s+([a-z]+)\(s\)/gi, '1 $1')
    .replace(/\(s\)/gi, 's')
    .replace(/\s*;\s*/g, '. ')
    .replace(/\(\s*\)/g, '')
    .replace(/\.\s*\./g, '.')
    .replace(/\s+([.,;:])/g, '$1')
    .replace(/\s{2,}/g, ' ')
    .trim();

  return out;
}

/**
 * Extract faithful paragraphs or explicit steps from an existing recommendation.
 * Never invents steps or omits material uncertainty.
 */
export function parseRecommendationDisplay(recommendation) {
  if (!recommendation) {
    return {
      actionParagraphs: [],
      actionSteps: [],
      rationaleParagraphs: [],
      limitationsText: '',
      resources: [],
    };
  }

  const refs = recommendation.supporting_resource_references || [];
  const cleanedAction = humanizeTechnicalText(recommendation.recommended_support_action, refs);
  const cleanedRationale = humanizeTechnicalText(recommendation.reason_for_recommendation, refs);
  const cleanedLimitations = humanizeTechnicalText(recommendation.relevant_limitations, refs);

  // Extract explicit numbered or bulleted steps only if genuinely structured that way.
  const lines = cleanedAction
    .split(/\n+/)
    .map((l) => l.trim())
    .filter(Boolean);

  const bulletOrNumberedLines = lines.filter((l) => /^(\d+[.)]|[-*•]|Step\s+\d+:)/i.test(l));
  let actionSteps = [];
  let actionParagraphs = [];

  if (bulletOrNumberedLines.length >= 2 && bulletOrNumberedLines.length === lines.length) {
    actionSteps = lines.map((l) => l.replace(/^(\d+[.)]|[-*•]|Step\s+\d+:)\s*/i, '').trim());
  } else {
    // Check for inline numbered patterns like "1) ... 2) ..."
    const inlineParts = cleanedAction
      .split(/\s+(?=\d+[.)]\s+[A-Z])/)
      .map((s) => s.trim())
      .filter(Boolean);
    if (inlineParts.length >= 2 && /^\d+[.)]/.test(inlineParts[0])) {
      actionSteps = inlineParts.map((s) => s.replace(/^\d+[.)]\s*/, '').trim());
    } else if (lines.length > 1) {
      actionParagraphs = lines;
    } else if (cleanedAction.length > 210) {
      const sentences = cleanedAction.split(/(?<=[.!?])\s+(?=[A-Z])/).filter(Boolean);
      for (let i = 0; i < sentences.length; i += 2) {
        actionParagraphs.push(sentences.slice(i, i + 2).join(' '));
      }
    } else if (cleanedAction) {
      actionParagraphs = [cleanedAction];
    }
  }

  const rationaleLines = cleanedRationale
    .split(/\n+/)
    .map((l) => l.trim())
    .filter(Boolean);
  let rationaleParagraphs = [];
  if (rationaleLines.length > 1) {
    rationaleParagraphs = rationaleLines;
  } else if (cleanedRationale.length > 220) {
    const sentences = cleanedRationale.split(/(?<=[.!?])\s+(?=[A-Z])/).filter(Boolean);
    for (let i = 0; i < sentences.length; i += 2) {
      rationaleParagraphs.push(sentences.slice(i, i + 2).join(' '));
    }
  } else if (cleanedRationale) {
    rationaleParagraphs = [cleanedRationale];
  }

  const resources = refs.map((ref, idx) => ({
    key: ref.resource_id || `res-${idx}`,
    id: ref.resource_id || '',
    title: resolveResourceTitle(ref.resource_id, refs, ref.title),
    department: ref.department || KB_RESOURCES[ref.resource_id]?.department || '',
  }));

  return {
    actionParagraphs,
    actionSteps,
    rationaleParagraphs,
    limitationsText: cleanedLimitations,
    resources,
  };
}

/**
 * Deterministic, grammatically natural summary of why a student needs support,
 * derived strictly from structured backend fields without clinical inference.
 */
export function buildSupportNeedOverview({ alertDetail, studentDetail }) {
  if (!alertDetail) {
    return {
      summarySentences: [],
      supportingPoints: [],
      studentQuote: null,
    };
  }

  const triggeredRules = Array.isArray(alertDetail.triggered_rules)
    ? alertDetail.triggered_rules
    : [];
  const ruleIds = new Set(triggeredRules.map((r) => r?.rule_id).filter(Boolean));
  const facts = alertDetail.student_reported_facts || {};
  const requests = Array.isArray(studentDetail?.support_requests)
    ? studentDetail.support_requests
    : [];
  const unresolvedRequests = requests.filter((r) => r?.status && r.status !== 'resolved');
  const unresolvedCount =
    studentDetail?.unresolved_requests_count ??
    (unresolvedRequests.length > 0 ? unresolvedRequests.length : 0);
  const maxDaysWaiting =
    studentDetail?.max_days_waiting ??
    (unresolvedRequests.length > 0
      ? Math.max(...unresolvedRequests.map((r) => Number(r?.days_waiting || 0)))
      : 0);

  const summarySentences = [];
  const supportingPoints = [];

  // 1. Open support requests & response delay
  if (unresolvedCount > 0) {
    const countWord = formatSmallCount(unresolvedCount);
    const reqPhrase =
      unresolvedCount === 1
        ? 'one outstanding support request'
        : `${countWord} outstanding support requests`;

    if (maxDaysWaiting > 0) {
      const waitPhrase =
        unresolvedCount === 1
          ? `${maxDaysWaiting} ${maxDaysWaiting === 1 ? 'day' : 'days'}`
          : `up to ${maxDaysWaiting} ${maxDaysWaiting === 1 ? 'day' : 'days'}`;
      summarySentences.push(
        `The student has ${reqPhrase} and has been waiting ${waitPhrase} for assistance.`,
      );
    } else {
      summarySentences.push(`The student has ${reqPhrase} awaiting department follow-up.`);
    }

    const depts = [...new Set(unresolvedRequests.map((r) => r?.department).filter(Boolean))];
    if (depts.length > 1) {
      supportingPoints.push(`Open inquiries span ${depts.length} offices (${depts.join(', ')}).`);
    } else if (depts.length === 1) {
      supportingPoints.push(`Current open inquiry is routed to ${depts[0]}.`);
    }
  } else if (requests.length >= 2 || ruleIds.has('RULE_REPEATED_REQUESTS')) {
    const totalCount = requests.length || facts.support_requests_count || 2;
    const totalWord = formatSmallCount(totalCount);
    const depts = [...new Set(requests.map((r) => r?.department).filter(Boolean))];
    if (depts.length > 1) {
      summarySentences.push(
        `The student has submitted ${totalWord} support inquiries across ${depts.join(' and ')}.`,
      );
    } else {
      summarySentences.push(`The student has submitted ${totalWord} separate support inquiries.`);
    }
  }

  // 2. Explicit academic difficulties or requested help
  const difficulties = Array.isArray(facts.self_reported_academic_difficulties)
    ? facts.self_reported_academic_difficulties.filter(Boolean)
    : [];
  const requestedAssistance = facts.requested_assistance_type || '';
  if (
    difficulties.length > 0 ||
    facts.explicit_assistance_requested ||
    ruleIds.has('RULE_EXPLICIT_ACADEMIC_DIFFICULTY')
  ) {
    if (difficulties.length > 0 && requestedAssistance) {
      summarySentences.push(
        `In a voluntary check-in, the student reported difficulties with ${difficulties.join(', ')} and asked for ${requestedAssistance}.`,
      );
    } else if (difficulties.length > 0) {
      summarySentences.push(
        `In a voluntary check-in, the student noted academic challenges involving ${difficulties.join(', ')}.`,
      );
    } else if (requestedAssistance) {
      summarySentences.push(
        `The student explicitly requested assistance with ${requestedAssistance}.`,
      );
    } else {
      summarySentences.push(
        'The student reported academic difficulties during a voluntary check-in.',
      );
    }
  }

  // 3. Consented academic engagement change (respecting consent strictly)
  const consentGranted = studentDetail ? studentDetail.consent_engagement_tracking : true;
  if (consentGranted && ruleIds.has('RULE_CONSENT_ENGAGEMENT_CHANGE')) {
    const engagementSummary = buildAcademicEngagementSummary(studentDetail);
    if (engagementSummary.observationsHeadline) {
      summarySentences.push(engagementSummary.observationsHeadline);
    } else {
      summarySentences.push(
        "With the student's consent, recent course participation shows a multi-week decline below their earlier baseline.",
      );
    }
  }

  // 4. Historical baseline context
  if (summarySentences.length === 0 && ruleIds.has('RULE_HISTORICAL_RESOLVED_NEED')) {
    summarySentences.push(
      'This historical record captures previously resolved student support inquiries.',
    );
  }

  // Fallback to cleaned concise summary if structured details yielded nothing yet
  if (summarySentences.length === 0 && alertDetail.concise_summary) {
    summarySentences.push(formatObservationSummary(alertDetail.concise_summary));
  }

  // Student quotation extraction (prefer observation quote if timestamped, else alert reported fact)
  let studentQuote = null;
  const quotedObs = (studentDetail?.observations || []).find(
    (o) => typeof o?.feedback_text === 'string' && o.feedback_text.trim().length > 0,
  );
  if (quotedObs) {
    studentQuote = {
      text: quotedObs.feedback_text.trim(),
      dateLabel: quotedObs.observed_at ? formatDateTime(quotedObs.observed_at) : null,
    };
  } else if (typeof facts.latest_feedback_text === 'string' && facts.latest_feedback_text.trim()) {
    studentQuote = {
      text: facts.latest_feedback_text.trim(),
      dateLabel: null,
    };
  }

  return {
    summarySentences,
    supportingPoints,
    studentQuote,
  };
}

/**
 * Produce factual, non-clinical comparisons from consented 8-week observations.
 */
export function buildAcademicEngagementSummary(studentDetail) {
  if (!studentDetail) {
    return {
      consentRestricted: false,
      hasData: false,
      observationsHeadline: '',
      attendanceStatement: '',
      lmsStatement: '',
      assignmentStatement: '',
      completenessNote: '',
      observedWeeks: 0,
      totalWeeks: 0,
    };
  }

  if (!studentDetail.consent_engagement_tracking) {
    return {
      consentRestricted: true,
      hasData: false,
      observationsHeadline:
        'Course activity indicators are hidden because tracking consent is absent or withdrawn.',
      attendanceStatement: '',
      lmsStatement: '',
      assignmentStatement: '',
      completenessNote: '',
      observedWeeks: 0,
      totalWeeks: 0,
    };
  }

  const hist = studentDetail.engagement_history || {};
  const rawWeeks = Array.isArray(hist.weekly_observations) ? hist.weekly_observations : [];
  const availableWeeks = rawWeeks.filter(
    (w) => w?.consent_status !== false && w?.observation_available !== false,
  );
  const observedWeeks = availableWeeks.length;
  const totalWeeks = rawWeeks.length;

  const attCur =
    typeof hist.attendance_rate_current === 'number' ? hist.attendance_rate_current : null;
  const attAvg =
    typeof hist.attendance_rate_4wk_avg === 'number' ? hist.attendance_rate_4wk_avg : null;

  const lmsCur =
    typeof hist.lms_logins_current_week === 'number' ? hist.lms_logins_current_week : null;
  const lmsAvg =
    typeof hist.lms_logins_4wk_avg === 'number' ? hist.lms_logins_4wk_avg : null;

  let attendanceStatement = '';
  let attendanceTrend = null;
  if (attCur !== null && attAvg !== null) {
    const diff = attCur - attAvg;
    if (diff <= -0.08) {
      attendanceStatement =
        "Attendance has decreased compared with the student's recent four-week average.";
      attendanceTrend = 'down';
    } else if (diff >= 0.08) {
      attendanceStatement =
        "Attendance has improved compared with the student's recent four-week average.";
      attendanceTrend = 'up';
    } else {
      attendanceStatement =
        "Attendance remains stable compared with the student's recent average.";
      attendanceTrend = 'stable';
    }
  } else if (attCur === null) {
    attendanceStatement = 'Recent attendance observations have not been recorded.';
  }

  let lmsStatement = '';
  let lmsTrend = null;
  if (lmsCur !== null && lmsAvg !== null && lmsAvg > 0) {
    const pctChange = (lmsCur - lmsAvg) / lmsAvg;
    if (pctChange <= -0.25) {
      lmsStatement =
        'Online course activity has decreased compared with the recent baseline.';
      lmsTrend = 'down';
    } else if (pctChange >= 0.25) {
      lmsStatement =
        'Online course activity has increased compared with the recent baseline.';
      lmsTrend = 'up';
    } else {
      lmsStatement =
        'Online course activity remains steady compared with the recent baseline.';
      lmsTrend = 'stable';
    }
  } else if (lmsCur === null) {
    lmsStatement = 'Recent online course activity has not been recorded.';
  }

  let assignmentStatement = '';
  const assignVals = availableWeeks
    .map((w) => w?.assignment_completion_rate)
    .filter((v) => typeof v === 'number');
  if (assignVals.length >= 4) {
    const recent = assignVals[assignVals.length - 1];
    const baseline =
      assignVals.slice(0, Math.min(4, assignVals.length)).reduce((a, b) => a + b, 0) /
      Math.min(4, assignVals.length);
    const diff = recent - baseline;
    if (diff <= -0.1) {
      assignmentStatement =
        'Assignment completion has dropped relative to earlier recorded weeks.';
    } else if (diff >= 0.1) {
      assignmentStatement =
        'Assignment completion has risen relative to earlier recorded weeks.';
    } else {
      assignmentStatement =
        'Assignment completion remains consistent with earlier recorded weeks.';
    }
  }

  let observationsHeadline = '';
  if (attendanceTrend === 'down' && lmsTrend === 'down') {
    observationsHeadline =
      "Both course attendance and online course activity have declined compared with the student's recent four-week average.";
  } else if (attendanceTrend === 'down') {
    observationsHeadline = attendanceStatement;
  } else if (lmsTrend === 'down') {
    observationsHeadline = lmsStatement;
  } else if (attendanceStatement || lmsStatement) {
    observationsHeadline = [attendanceStatement, lmsStatement].filter(Boolean).join(' ');
  }

  let completenessNote = '';
  if (totalWeeks > 0 && observedWeeks < totalWeeks) {
    completenessNote = `${observedWeeks} of ${totalWeeks} weeks have recorded course observations. Unrecorded weeks remain blank rather than counting as zero.`;
  } else if (totalWeeks > 0) {
    completenessNote = `Based on ${observedWeeks} weeks of consented course participation records.`;
  }

  return {
    consentRestricted: false,
    hasData: totalWeeks > 0 || attCur !== null || lmsCur !== null,
    observationsHeadline,
    attendanceStatement,
    lmsStatement,
    assignmentStatement,
    completenessNote,
    observedWeeks,
    totalWeeks,
  };
}

/**
 * Separate human-authored coordinator notes from system-generated evidence-refresh messages.
 */
export function partitionCoordinatorNotes(rawNotes) {
  if (!rawNotes || typeof rawNotes !== 'string') {
    return { humanNotes: '', systemAuditEntries: [] };
  }

  const lines = rawNotes
    .split(/\n+/)
    .map((l) => l.trim())
    .filter(Boolean);

  const humanLines = [];
  const systemAuditEntries = [];

  for (const line of lines) {
    if (/^\[Refreshed evidence\]/i.test(line)) {
      const cleaned = line
        .replace(/^\[Refreshed evidence\]\s*/i, '')
        .replace(/\b(RULE_[A-Z0-9_]+)\b/g, (_, id) => formatRuleLabel(id));

      systemAuditEntries.push({
        title: 'Support criteria refreshed automatically',
        summary: humanizeTechnicalText(cleaned),
        rawText: line,
      });
    } else {
      humanLines.push(line);
    }
  }

  return {
    humanNotes: humanLines.join('\n'),
    systemAuditEntries,
  };
}
