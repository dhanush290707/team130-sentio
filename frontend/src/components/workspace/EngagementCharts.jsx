import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { Lock } from 'lucide-react';

const shortWeekFormatter = new Intl.DateTimeFormat(undefined, {
  month: 'short',
  day: 'numeric',
});

function formatWeekLabel(dateStr) {
  if (!dateStr) return '—';
  const dt = new Date(`${dateStr}T00:00:00Z`);
  if (Number.isNaN(dt.getTime())) return dateStr;
  return shortWeekFormatter.format(dt);
}

function CustomTooltip({ active, payload, label, unitSuffix = '' }) {
  if (!active || !payload || payload.length === 0) return null;
  const row = payload[0]?.payload;
  return (
    <div className="chart-tooltip">
      <div className="chart-tooltip-title">Week of {row?.rawDate || label}</div>
      {row && !row.available ? (
        <div className="chart-tooltip-missing">No observation recorded</div>
      ) : (
        payload.map((entry) => (
          <div key={entry.dataKey} className="chart-tooltip-row">
            <span style={{ color: entry.color, fontWeight: 600 }}>{entry.name}:</span>
            <span>
              {entry.value === null || entry.value === undefined
                ? 'Not recorded'
                : `${entry.value}${unitSuffix}`}
            </span>
          </div>
        ))
      )}
    </div>
  );
}

export default function EngagementCharts({ student }) {
  if (!student) return null;

  if (!student.consent_engagement_tracking) {
    return (
      <div className="consent-restricted-box" role="region" aria-label="Consent notice">
        <Lock size={16} aria-hidden="true" />
        <div>
          <div className="consent-restricted-title">
            Academic engagement observations restricted
          </div>
          <p className="consent-restricted-text">
            This student has not granted consent for academic engagement tracking (or consent has
            been withdrawn). Protected attendance, LMS activity, and assignment series are hidden.
          </p>
        </div>
      </div>
    );
  }

  const rawWeeks = student.engagement_history?.weekly_observations || [];
  if (!Array.isArray(rawWeeks) || rawWeeks.length === 0) {
    return (
      <div className="empty-subpanel">
        No weekly academic engagement observations are available in this record.
      </div>
    );
  }

  const chartData = rawWeeks.map((week) => {
    const isAvailable =
      week?.consent_status !== false && week?.observation_available !== false;
    return {
      rawDate: week?.week_date || '',
      weekLabel: formatWeekLabel(week?.week_date),
      available: isAvailable,
      attendancePct:
        isAvailable && typeof week?.attendance_rate === 'number'
          ? Math.round(week.attendance_rate * 100)
          : null,
      assignmentPct:
        isAvailable && typeof week?.assignment_completion_rate === 'number'
          ? Math.round(week.assignment_completion_rate * 100)
          : null,
      lmsActivity:
        isAvailable && typeof week?.lms_activity === 'number'
          ? week.lms_activity
          : null,
    };
  });

  const observedCount = chartData.filter((d) => d.available).length;
  const hasAnyNumericData = chartData.some(
    (d) => d.attendancePct !== null || d.assignmentPct !== null || d.lmsActivity !== null,
  );

  if (!hasAnyNumericData) {
    return (
      <div className="empty-subpanel">
        {observedCount} of {chartData.length} weeks contain usable engagement observations. Missing
        observations are shown as gaps rather than zero values.
      </div>
    );
  }

  return (
    <div className="charts-wrapper">
      <p className="charts-caption">
        Showing {observedCount} of {chartData.length} recorded weeks (consented participation data).
        Missing weeks appear as gaps rather than zero values. These metrics reflect academic course
        activity and are not clinical indicators.
      </p>

      <div className="charts-grid">
        <div className="chart-box">
          <div className="chart-box-header">
            <h4 className="chart-box-title">Attendance & Assignment Completion</h4>
            <span className="chart-unit-label">Percentage (0–100%)</span>
          </div>
          <div style={{ width: '100%', height: 215 }}>
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={chartData} margin={{ top: 8, right: 12, left: -12, bottom: 4 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis
                  dataKey="weekLabel"
                  tick={{ fontSize: 12, fill: '#64748b' }}
                  tickLine={false}
                />
                <YAxis
                  domain={[0, 100]}
                  ticks={[0, 25, 50, 75, 100]}
                  tick={{ fontSize: 12, fill: '#64748b' }}
                  tickFormatter={(v) => `${v}%`}
                  tickLine={false}
                />
                <Tooltip content={<CustomTooltip unitSuffix="%" />} />
                <Legend wrapperStyle={{ fontSize: '13px' }} />
                <Line
                  type="monotone"
                  dataKey="attendancePct"
                  name="Attendance"
                  stroke="#10243A"
                  strokeWidth={2}
                  dot={{ r: 3.5, fill: '#10243A' }}
                  activeDot={{ r: 5 }}
                  connectNulls={false}
                />
                <Line
                  type="monotone"
                  dataKey="assignmentPct"
                  name="Assignments"
                  stroke="#0D9488"
                  strokeWidth={2}
                  strokeDasharray="4 3"
                  dot={{ r: 3.5, fill: '#0D9488' }}
                  activeDot={{ r: 5 }}
                  connectNulls={false}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="chart-box">
          <div className="chart-box-header">
            <h4 className="chart-box-title">Weekly LMS Activity</h4>
            <span className="chart-unit-label">Activity count</span>
          </div>
          <div style={{ width: '100%', height: 215 }}>
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={chartData} margin={{ top: 8, right: 12, left: -12, bottom: 4 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis
                  dataKey="weekLabel"
                  tick={{ fontSize: 12, fill: '#64748b' }}
                  tickLine={false}
                />
                <YAxis
                  allowDecimals={false}
                  domain={[0, 'auto']}
                  tick={{ fontSize: 12, fill: '#64748b' }}
                  tickLine={false}
                />
                <Tooltip content={<CustomTooltip unitSuffix=" events" />} />
                <Legend wrapperStyle={{ fontSize: '13px' }} />
                <Line
                  type="monotone"
                  dataKey="lmsActivity"
                  name="LMS Activity"
                  stroke="#1E4268"
                  strokeWidth={2}
                  dot={{ r: 3.5, fill: '#1E4268' }}
                  activeDot={{ r: 5 }}
                  connectNulls={false}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>
    </div>
  );
}
