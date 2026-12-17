// Duplicate check and CSV backup, matching the desktop app.

const normalize = (title) => title.toLowerCase().replace(/&/g, 'and').split(/\s+/).filter(Boolean).join(' ');

// Same score as rapidfuzz's token_sort_ratio, used by the desktop: words sorted,
// then 200 x (longest common subsequence) / (total length).
export function similarity(a, b) {
  const x = normalize(a).split(' ').sort().join(' ');
  const y = normalize(b).split(' ').sort().join(' ');
  if (!x.length && !y.length) return 100;
  let previous = new Array(y.length + 1).fill(0);
  for (let i = 1; i <= x.length; i++) {
    const row = [0];
    for (let j = 1; j <= y.length; j++) {
      row[j] = x[i - 1] === y[j - 1] ? previous[j - 1] + 1 : Math.max(previous[j], row[j - 1]);
    }
    previous = row;
  }
  return (200 * previous[y.length]) / (x.length + y.length);
}

const overlap = (a, b) => a.date <= (b.endDate || b.date) && b.date <= (a.endDate || a.date);

// Groups of likely duplicates: { primary, duplicates: [...] }, as find_duplicates() on the desktop.
export function findDuplicates(events, threshold = 88) {
  const groups = [];
  const used = new Set();
  events.forEach((event, index) => {
    if (used.has(event.id)) return;
    const matches = events.slice(index + 1).filter((other) =>
      !used.has(other.id) && overlap(event, other) && similarity(event.title, other.title) >= threshold);
    if (matches.length) {
      groups.push({ primary: event, duplicates: matches });
      used.add(event.id);
      matches.forEach((m) => used.add(m.id));
    }
  });
  return groups;
}

const FIELDS = ['title', 'start_date', 'end_date', 'start_time', 'end_time', 'all_day', 'location',
  'description', 'category', 'calendar_name', 'recurrence_rule', 'approved', 'needs_review',
  'warnings', 'source_file', 'source_page', 'raw_text'];

const cell = (value) => {
  const text = String(value ?? '');
  return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
};

// Same columns as the desktop's CSV backup, so either app's backup opens the same way.
export function toCSV(events, defaultCalendar = 'Family') {
  const rows = events.map((e) => ({
    title: e.title,
    start_date: e.date,
    end_date: e.endDate && e.endDate !== e.date ? e.endDate : '',
    start_time: e.start ? `${e.start}:00` : '',
    end_time: e.start && e.end ? `${e.end}:00` : '',
    all_day: e.start ? 'False' : 'True',
    location: e.location || '',
    description: e.description || '',
    category: e.category || 'Other',
    calendar_name: e.calendar || defaultCalendar,
    recurrence_rule: e.rrule || '',
    approved: e.include ? 'True' : 'False',
    needs_review: e.note || (e.confidence ?? 1) < 0.6 ? 'True' : 'False',
    warnings: e.note || '',
    source_file: e.source || '',
    source_page: '',
    raw_text: '',
  }));
  return `\ufeff${[FIELDS.join(','), ...rows.map((r) => FIELDS.map((f) => cell(r[f])).join(','))].join('\r\n')}\r\n`;
}
