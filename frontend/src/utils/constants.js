export const ACADEMIC_DEPARTMENTS = [
  'Computer Science',
  'Mechanical Engineering',
  'Business Administration',
  'Psychology',
  'Biological Sciences',
  'Mathematics',
  'Humanities',
  'Nursing & Health Sciences',
  'Architecture',
  'Law',
  'Economics',
  'Fine Arts',
];

export const SUPPORT_DEPARTMENTS = [
  'Academic Advising',
  'Peer Mentoring & Tutoring',
  'Student Wellbeing',
  'Financial Aid',
  'Accessibility Services',
];

export const PRIORITY_OPTIONS = [
  { value: 'high', label: 'High priority' },
  { value: 'medium', label: 'Medium priority' },
  { value: 'low', label: 'Low priority' },
  { value: 'none', label: 'No priority' },
];

export const CLOSED_ACTION_STATUSES = new Set([
  'Resolved',
  'Closed Incomplete',
  'Closed Skipped',
]);

export function isClosedActionStatus(status) {
  return CLOSED_ACTION_STATUSES.has(status);
}
