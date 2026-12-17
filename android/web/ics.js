// Local ("floating") times: a 08:00 shift stays 08:00 on the phone's calendar.
const stamp = (date, time) => date.replaceAll('-', '') + (time ? `T${time.replace(':', '')}00` : '');
const escape = (s) => s.replace(/\\/g, '\\\\').replace(/;/g, '\\;').replace(/,/g, '\\,').replace(/\r?\n/g, '\\n');
export const nextDay = (date) => new Date(Date.parse(date) + 86400000).toISOString().slice(0, 10);
const addDays = (date, days) => new Date(Date.parse(date) + days * 86400000).toISOString().slice(0, 10);
const MIN_WEEKLY_REPEATS = 4;

// Where an event ends, repairing an end that is not after its start.
export function span(e) {
  if (!e.start) return { allDay: true, endDate: nextDay(e.endDate > e.date ? e.endDate : e.date) };
  const end = e.end || e.start;
  let endDate = e.endDate || e.date;
  if (`${endDate}T${end}` <= `${e.date}T${e.start}`) endDate = nextDay(e.date);
  return { allDay: false, end, endDate };
}

// 64-bit FNV-1a, identical to stable_key() in app/export/ics_exporter.py, so the
// phone and the desktop give the same event the same ID. A calendar that gets
// an ID it already has updates that event instead of adding a duplicate.
export function stableKey(...parts) {
  let value = 0xcbf29ce484222325n;
  for (const byte of new TextEncoder().encode(parts.join('\x1f'))) {
    value ^= BigInt(byte);
    value = (value * 0x100000001b3n) & 0xffffffffffffffffn;
  }
  return value.toString(16).padStart(16, '0');
}

export const eventUid = (e, calendar = e.calendar || 'Family') =>
  stableKey(e.title.toLowerCase().split(/\s+/).filter(Boolean).join(' '), e.date, e.start || '', calendar.toLowerCase());

// Minutes that the zone is ahead of UTC at the given instant.
function zoneOffset(zone, utcMillis) {
  const parts = Object.fromEntries(new Intl.DateTimeFormat('en-US', {
    timeZone: zone, hourCycle: 'h23', year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', second: '2-digit',
  }).formatToParts(new Date(utcMillis)).map((p) => [p.type, p.value]));
  const asUtc = Date.UTC(parts.year, parts.month - 1, parts.day, parts.hour % 24, parts.minute, parts.second);
  return (asUtc - utcMillis) / 60000;
}

// "2027-01-15" + "18:00" in a named zone -> "20270115T230000Z" (UTC), daylight time included.
export function utcStamp(date, time, zone) {
  const [y, m, d] = date.split('-').map(Number);
  const [hh, mm] = time.split(':').map(Number);
  const wall = Date.UTC(y, m - 1, d, hh, mm);
  let utc = wall - zoneOffset(zone, wall) * 60000;
  utc = wall - zoneOffset(zone, utc) * 60000;  // second pass settles daylight-time changes
  return new Date(utc).toISOString().replace(/[-:]|\.\d+/g, '');
}

// Same rules as combine_weekly_repeats() on the desktop: an unbroken run of at
// least four copies exactly a week apart becomes one weekly repeating event.
export function combineWeekly(events, minimum = MIN_WEEKLY_REPEATS) {
  const result = [];
  const groups = new Map();
  for (const e of events) {
    if (e.rrule) { result.push([e, 1]); continue; }
    const length = Math.round((Date.parse(e.endDate || e.date) - Date.parse(e.date)) / 86400000);
    const key = JSON.stringify([e.title.toLowerCase().split(/\s+/).join(' '), e.start, e.end, length, e.location || '', e.description || '']);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(e);
  }
  for (const members of groups.values()) {
    members.sort((a, b) => a.date.localeCompare(b.date));
    let run = [];
    const flush = () => {
      if (run.length >= minimum) result.push([run[0], run.length]);
      else run.forEach((e) => result.push([e, 1]));
      run = [];
    };
    for (const e of members) {
      if (run.length && e.date === run.at(-1).date) { result.push([e, 1]); continue; }
      if (run.length && e.date !== addDays(run.at(-1).date, 7)) flush();
      run.push(e);
    }
    flush();
  }
  return result.sort(([a], [b]) => `${a.date}T${a.start || ''}`.localeCompare(`${b.date}T${b.start || ''}`));
}

// Lines longer than 75 bytes must be folded (RFC 5545 section 3.1).
function fold(line) {
  const bytes = new TextEncoder().encode(line);
  if (bytes.length <= 75) return line;
  const out = [];
  let current = '';
  let size = 0;
  for (const ch of line) {
    const n = new TextEncoder().encode(ch).length;
    if (size + n > (out.length ? 74 : 75)) { out.push(current); current = ''; size = 0; }
    current += ch; size += n;
  }
  out.push(current);
  return out.join('\r\n ');
}

// zone: "" keeps local ("floating") times, which follow the phone; a name such as
// "America/Toronto" fixes each time in that zone, as the desktop app does.
export function toICS(events, { combine = true, zone = '', calendarName = '' } = {}) {
  const now = new Date().toISOString().replace(/[-:]|\.\d+/g, '');
  const lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Family Calendar Converter//Android//EN', 'CALSCALE:GREGORIAN', 'METHOD:PUBLISH'];
  if (calendarName) lines.push(`X-WR-CALNAME:${escape(calendarName)}`);
  if (zone) lines.push(`X-WR-TIMEZONE:${zone}`);
  const when = (date, time) => (zone ? utcStamp(date, time, zone) : stamp(date, time));
  const used = new Map();
  const pairs = combine ? combineWeekly(events) : events.map((e) => [e, 1]);
  for (const [e, count] of pairs) {
    const s = span(e);
    let uid = eventUid(e);
    used.set(uid, (used.get(uid) ?? 0) + 1);
    if (used.get(uid) > 1) uid = `${uid}-${used.get(uid)}`;
    lines.push('BEGIN:VEVENT', `UID:${uid}@familycalendarconverter`, `DTSTAMP:${now}`, `SUMMARY:${escape(e.title)}`);
    if (s.allDay) lines.push(`DTSTART;VALUE=DATE:${stamp(e.date)}`, `DTEND;VALUE=DATE:${stamp(s.endDate)}`);
    else lines.push(`DTSTART:${when(e.date, e.start)}`, `DTEND:${when(s.endDate, s.end)}`);
    if (e.location) lines.push(`LOCATION:${escape(e.location)}`);
    if (e.description) lines.push(`DESCRIPTION:${escape(e.description)}`);
    if (e.category) lines.push(`CATEGORIES:${escape(e.category)}`);
    if (e.rrule) lines.push(`RRULE:${e.rrule.replace(/^RRULE:/, '')}`);
    else if (count > 1) lines.push(`RRULE:FREQ=WEEKLY;COUNT=${count}`);
    lines.push('END:VEVENT');
  }
  lines.push('END:VCALENDAR');
  return `${lines.map(fold).join('\r\n')}\r\n`;
}
