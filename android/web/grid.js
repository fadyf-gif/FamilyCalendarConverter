// Port of grid_extractor.py: read a ruled Sunday-to-Saturday staff schedule
// one cell line at a time.
import { blur, crop, resize } from './image.js';

const WEEKDAYS = ['sunday', 'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday'];
const MONTHS = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'];
const INK = 110, LOW = 0.7, MIN_SHIFTS = 6;
// [grey, blur, shrink, padding, gamma]
const VARIANTS = [[false, 0.10, 1.00, 0.42, 1.0], [false, 0.10, 1.00, 0.25, 0.55],
  [true, 0.10, 0.75, 0.25, 0.55], [false, 0.00, 1.00, 0.33, 1.0], [false, 0.07, 0.55, 0.25, 1.0]];
const THIN = new Set('iIl1tjfr');
const SHIFT = /^(.*?[A-Za-z].*?)[\s|:]*(?<![0-9])([0-9Oo]{4}|[0-9]{3})\s*[-–—~.:]+\s*([0-9Oo]{4}|[0-9]{3})(?![0-9])(.*)$/;
const DAY_LABEL = /^(?:([A-Za-z]{3,9})\.?\s*)?(\d{1,2})$/;

export function lcsRatio(a, b) {
  const row = new Array(b.length + 1).fill(0);
  for (const ch of a) {
    let diag = 0;
    for (let j = 1; j <= b.length; j++) {
      const up = row[j];
      row[j] = ch === b[j - 1] ? diag + 1 : Math.max(row[j], row[j - 1]);
      diag = up;
    }
  }
  return a.length + b.length ? (2 * row[b.length]) / (a.length + b.length) : 0;
}

export function findColumns(ink, width, height) {
  const share = new Float64Array(width);
  for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) share[x] += ink[y * width + x];
  for (const threshold of [0.35, 0.2, 0.1]) {
    const borders = [];
    for (let x = 0; x < width; x++) {
      if (share[x] / height > threshold && (!borders.length || x - borders.at(-1) > 4)) borders.push(x);
    }
    let best = null, bestError = 0.06;
    borders.forEach((first, i) => {
      for (const last of borders.slice(i + 7)) {
        const pitch = (last - first) / 7;
        if (pitch < width / 14) continue;
        const chosen = Array.from({ length: 8 }, (_, n) => borders.reduce((p, x) =>
          (Math.abs(x - first - n * pitch) < Math.abs(p - first - n * pitch) ? x : p)));
        const error = Math.max(...chosen.map((x, n) => Math.abs(x - first - n * pitch))) / pitch;
        if (error < bestError) { best = chosen; bestError = error; }
      }
    });
    if (best) return best;
  }
  return null;
}

export function findTextLines(ink, width, height, columns) {
  const lines = [], maxHeight = Math.floor((columns[7] - columns[0]) / 21);
  for (let column = 0; column < 7; column++) {
    const left = columns[column] + 4, right = columns[column + 1] - 3, w = right - left;
    const cell = new Uint8Array(w * height), downs = new Float64Array(w);
    for (let y = 0; y < height; y++) {
      let n = 0;
      for (let x = 0; x < w; x++) n += ink[y * width + left + x];
      if (n / w > 0.6) continue;                          // horizontal border
      for (let x = 0; x < w; x++) { cell[y * w + x] = ink[y * width + left + x]; downs[x] += cell[y * w + x]; }
    }
    for (let x = 0; x < w; x++) {
      if (downs[x] / height > 0.35) for (let y = 0; y < height; y++) cell[y * w + x] = 0;
    }
    let top = -1;
    for (let y = 0; y <= height; y++) {
      let n = 0;
      if (y < height) for (let x = 0; x < w; x++) n += cell[y * w + x];
      if (n >= 2 && top < 0) top = y;
      if (n < 2 && top >= 0) {
        const bottom = y;
        if (bottom - top >= 9 && bottom - top <= maxHeight) {
          let x0 = w, x1 = 0;
          for (let r = top; r < bottom; r++) {
            for (let x = 0; x < w; x++) if (cell[r * w + x]) { x0 = Math.min(x0, x); x1 = Math.max(x1, x + 1); }
          }
          if (x1 - x0 >= 6) {
            lines.push({ column, top, bottom, left: Math.max(left + x0 - 5, left),
              right: Math.min(left + x1 + 5, right), text: '', confidence: 0 });
          }
        }
        top = -1;
      }
    }
  }
  return lines;
}

export function prepare(source, line, [grey, soften, shrink, pad, gamma]) {
  const height = line.bottom - line.top;
  const margin = Math.max(Math.round(height * pad), 2);
  let p = crop(source, line.left, Math.max(line.top - margin, 0), line.right, line.bottom + margin);
  if (soften) p = blur(p, height * soften);
  if (shrink !== 1) {
    p = resize(p, Math.max(Math.round(p.w * shrink), 1), Math.max(Math.round(p.h * shrink), 1), 'box');
  }
  p = resize(p, Math.max(Math.round((p.w * 48) / p.h), 1), 48, 'bicubic');
  if (grey) {
    for (let i = 0; i < p.d.length; i += 3) {
      const v = (p.d[i] * 299 + p.d[i + 1] * 587 + p.d[i + 2] * 114) / 1000;
      p.d[i] = p.d[i + 1] = p.d[i + 2] = v;
    }
  }
  if (gamma !== 1) for (let i = 0; i < p.d.length; i++) p.d[i] = Math.round(255 * (p.d[i] / 255) ** gamma);
  return p;
}

function vote(pairs) {
  const totals = new Map();
  let all = 0;
  for (const [value, score] of pairs) { totals.set(value, (totals.get(value) || 0) + score); all += score; }
  const [value, total] = [...totals].reduce((a, b) => (b[1] > a[1] ? b : a));
  return [value, total / (all || 1)];
}

export function consensus(readings) {
  const shifts = readings.map(([t, s]) => [SHIFT.exec(t), s]).filter(([m]) => m);
  if (shifts.length * 2 < readings.length) {
    const [text, share] = vote(readings);
    const best = Math.max(...readings.filter(([t]) => t === text).map(([, s]) => s));
    return [text, readings.length > 1 ? Math.min(best, share) : best];
  }
  const digits = (v) => v.toUpperCase().replaceAll('O', '0');
  const [name, a] = vote(shifts.map(([m, s]) => [m[1].trim().replace(/\s+/g, ' '), s]));
  const [start, b] = vote(shifts.map(([m, s]) => [digits(m[2]), s]));
  const [end, c] = vote(shifts.map(([m, s]) => [digits(m[3]), s]));
  const [rest] = vote(shifts.map(([m, s]) => [m[4].trim(), s]));
  return [`${name} ${start}-${end} ${rest}`.trim(), Math.min(a, b, c)];
}

async function readLine(source, line, recognize) {
  const readings = [];
  for (let i = 0; i < VARIANTS.length; i++) {
    // Stop early when the first two readings agree and are confident.
    if (i === 2 && readings.length === 2 && readings.every(([t, s]) => t === readings[0][0] && s > 0.9)) break;
    const [text, score] = await recognize(prepare(source, line, VARIANTS[i]));
    const clean = text.replace(/^[\s|_[\]]+|[\s|_[\]]+$/g, '');
    if (clean) readings.push([clean, score]);
  }
  if (readings.length) [line.text, line.confidence] = consensus(readings);
}

function weekdayOf(text) {
  const word = text.toLowerCase().replace(/[^a-z]/g, '');
  let best = null, score = 0.75;
  WEEKDAYS.forEach((day, i) => { const r = lcsRatio(word, day); if (r >= score) { best = i; score = r; } });
  return best;
}

function findHeaders(lines) {
  const found = lines.filter((l) => weekdayOf(l.text) !== null)
    .map((l) => [l.top, (weekdayOf(l.text) - l.column + 7) % 7]).sort((a, b) => a[0] - b[0]);
  const groups = [];
  for (const item of found) {
    if (groups.length && item[0] - groups.at(-1)[0][0] < 12) groups.at(-1).push(item);
    else groups.push([item]);
  }
  const headers = groups.map((g) => ({ top: g[0][0], size: g.length, first: Number(vote(g.map(([, f]) => [f, 1]))[0]) }));
  const strong = headers.filter((h) => h.size >= 3);
  if (!strong.length) return [];
  // In a blurry or tilted photo OCR may read only two day names in a later week's
  // header row. Two names that line up with the columns of a clearly read header
  // are enough; otherwise that whole week would be dated as the week above it.
  const offset = strong[0].first;
  return headers.filter((h) => h.size >= 3 || (h.size === 2 && h.first === offset)).map((h) => [h.top, h.first]);
}

const DAY = 86400000;
const iso = (ms) => new Date(ms).toISOString().slice(0, 10);

// The sheet has no year: take the one closest to today whose weekday matches.
function firstSunday(cells, firstWeekday, today) {
  const votes = [];
  for (const { week, column, items } of cells.values()) {
    for (const line of items.slice(0, 2)) {
      const label = DAY_LABEL.exec(line.text);
      const month = label && label[1] ? MONTHS.indexOf(label[1].slice(0, 3).toLowerCase()) : -1;
      if (month < 0) continue;
      const year = today.getUTCFullYear();
      const options = [];
      for (let y = year - 3; y < year + 4; y++) {
        const t = Date.UTC(y, month, Number(label[2]));
        if (new Date(t).getUTCMonth() === month && new Date(t).getUTCDay() === (firstWeekday + column) % 7) options.push(t);
      }
      if (options.length) {
        const best = options.reduce((p, t) => (Math.abs(t - today) < Math.abs(p - today) ? t : p));
        votes.push([best - (week * 7 + column) * DAY, 1]);
      }
    }
  }
  return votes.length ? Number(vote(votes)[0]) : null;
}

function nameDistance(read, known) {
  const clean = (s) => s.toLowerCase().replace(/[^a-z0-9]/g, '');
  const cost = (c) => (THIN.has(c) ? 0.4 : 1);
  const b = clean(known);
  let row = [0];
  for (const c of b) row.push(row.at(-1) + cost(c));
  for (const a of clean(read)) {
    const previous = row;
    row = [previous[0] + cost(a)];
    for (let j = 1; j <= b.length; j++) {
      const swap = a === b[j - 1] ? 0 : Math.max(cost(a), cost(b[j - 1]));
      row.push(Math.min(previous[j - 1] + swap, previous[j] + cost(a), row[j - 1] + cost(b[j - 1])));
    }
  }
  return row.at(-1);
}

function matchStaff(name, staff) {
  if (!staff.length) return [name, ''];
  const ranked = staff.map((k) => [nameDistance(name, k), k]).sort((a, b) => a[0] - b[0]);
  const [best, known] = ranked[0];
  if (best > Math.max(1.2, known.length * 0.35)) return [name, 'name is not in your staff list'];
  if (ranked.length > 1 && ranked[1][0] - best < 0.5 && best > 0) {
    return [known, `read as "${name}", could also be "${ranked[1][1]}"`];
  }
  return [known, ''];
}

const validTime = (text) => {
  const d = text.replace(/o/gi, '0').padStart(4, '0');
  const h = Number(d.slice(0, 2)), m = Number(d.slice(2));
  return (h < 24 || d === '2400') && m < 60 ? d : null;
};

function repairNames(shifts) {
  const counts = new Map();
  for (const s of shifts) counts.set(s.name, (counts.get(s.name) || 0) + 1);
  const known = [...counts].filter(([, n]) => n >= 3).map(([k]) => k);
  for (const s of shifts) {
    if (!known.length || known.includes(s.name)) continue;
    let best = null, score = 0.6;
    for (const k of known) {
      const r = lcsRatio(s.name.toLowerCase(), k.toLowerCase());
      if (r >= score) { best = k; score = r; }
    }
    if (best) { s.reasons.push(`name read as "${s.name}", changed to "${best}"`); s.name = best; }
    else s.reasons.push(`name "${s.name}" was not recognised`);
  }
}

function flagRareTimes(shifts) {
  const counts = new Map();
  for (const s of shifts) counts.set(s.start + s.end, (counts.get(s.start + s.end) || 0) + 1);
  for (const s of shifts) {
    const mine = s.start + s.end;
    for (const [other, count] of counts) {
      const differs = [...mine].filter((c, i) => c !== other[i]).length;
      if (differs === 1 && count >= 10 && count >= 8 * counts.get(mine)) {
        s.reasons.push(`rare time, check it is not ${other.slice(0, 4)}-${other.slice(4)}`);
        break;
      }
    }
  }
}

// source: {w,h,d} RGB, at least 1400 px wide. recognize: image -> [text, score]
export async function readSchedule(source, recognize, { staff = [], prefix = 'Pharmacy Shift', today = new Date(), progress = () => {} } = {}) {
  const { w: width, h: height, d } = source;
  const ink = new Uint8Array(width * height);
  for (let i = 0; i < ink.length; i++) ink[i] = Math.max(d[i * 3], d[i * 3 + 1], d[i * 3 + 2]) < INK ? 1 : 0;
  const columns = findColumns(ink, width, height);
  if (!columns) return null;
  const lines = findTextLines(ink, width, height, columns);
  for (let i = 0; i < lines.length; i++) {
    await readLine(source, lines[i], recognize);
    await progress((i + 1) / lines.length);
  }
  const headers = findHeaders(lines);
  if (!headers.length) return null;

  const tops = headers.map(([y]) => y);
  const gaps = tops.slice(1).map((y, i) => y - tops[i]).sort((a, b) => a - b);
  const pitch = gaps.length ? (gaps[(gaps.length - 1) >> 1] + gaps[gaps.length >> 1]) / 2 : 0;
  const weeks = [0];
  tops.slice(1).forEach((y, i) => weeks.push(weeks[i] + Math.max(1, Math.round((y - tops[i]) / pitch))));

  const cells = new Map();
  for (const line of [...lines].sort((a, b) => a.top - b.top)) {
    if (weekdayOf(line.text) !== null) continue;
    const index = tops.filter((y) => y < line.top).length - 1;
    let week;
    if (index >= 0) week = weeks[index] + (pitch ? Math.floor((line.top - tops[index]) / (pitch * 1.15)) : 0);
    else if (pitch && tops[0] - line.top <= pitch) week = -1;       // part week above first header
    else continue;
    const key = week * 7 + line.column;
    if (!cells.has(key)) cells.set(key, { week, column: line.column, items: [] });
    cells.get(key).items.push(line);
  }

  const start = firstSunday(cells, headers[0][1], today.getTime ? new Date(today.getTime()) : today);
  if (start === null) throw new Error('A schedule grid was found, but no month name could be read (such as "July 1").');
  const mismatched = new Set();
  for (const { week, column, items } of cells.values()) {
    const label = DAY_LABEL.exec(items[0].text);
    if (week >= 0 && label && Number(label[2]) !== new Date(start + (week * 7 + column) * DAY).getUTCDate()) mismatched.add(week);
  }

  const shifts = [], notes = [];
  for (const key of [...cells.keys()].sort((a, b) => a - b)) {
    const { week, items } = cells.get(key);
    const day = start + key * DAY;
    const dated = mismatched.has(week) ? ['day numbers in this week did not match, check the date'] : [];
    const texts = [];
    for (const line of items) {
      if (DAY_LABEL.test(line.text)) continue;
      const m = SHIFT.exec(line.text);
      if (m) {
        const [name, warning] = matchStaff(m[1].trim().replace(/\s+/g, ' ').replace(/^[ |.,:-]+|[ |.,:-]+$/g, ''), staff);
        const s = validTime(m[2]), e = validTime(m[3]);
        const tag = /\(([^)]+)\)/.exec(m[4]);
        const reasons = [...dated];
        if (warning) reasons.push(warning);
        if (!(s && e)) reasons.push(`time "${m[2]}-${m[3]}" could not be read`);
        if (line.confidence < LOW) reasons.push('hard to read, compare with the picture');
        shifts.push({ day, name, tag: tag ? ` (${tag[1]})` : '', start: s, end: e, reasons, star: /[*"”]/.test(m[4]) });
      } else if (week >= 0 && (line.text.match(/[A-Za-z]/g) || []).length >= 3) {
        const previous = texts.at(-1);
        if (previous && line.top - previous.bottom < previous.bottom - previous.top) {
          previous.text += ` - ${line.text}`;
          previous.bottom = line.bottom;
        } else texts.push({ ...line });
      }
    }
    for (const t of texts) {
      notes.push({ day, title: t.text, reasons: [...dated, ...(t.confidence < LOW || /\d{3}/.test(t.text) ? ['entry was hard to read'] : [])] });
    }
  }
  if (shifts.length < MIN_SHIFTS) return null;

  const valid = shifts.filter((s) => s.start && s.end);
  if (!staff.length) repairNames(valid);
  flagRareTimes(valid);

  const clock = (t) => `${t.slice(0, 2) === '24' ? '00' : t.slice(0, 2)}:${t.slice(2)}`;
  const events = shifts.map((s) => {
    const timed = Boolean(s.start && s.end);
    if (s.star) s.reasons.push('marked with ** on the schedule');
    return {
      title: `${prefix ? `${prefix} – ` : ''}${s.name}${s.tag}`,
      date: iso(s.day), endDate: iso(timed && clock(s.end) <= clock(s.start) ? s.day + DAY : s.day),
      start: timed ? clock(s.start) : '', end: timed ? clock(s.end) : '', note: s.reasons.join('; '),
    };
  });
  for (const n of notes) events.push({ title: n.title, date: iso(n.day), endDate: iso(n.day), start: '', end: '', note: n.reasons.join('; ') });
  events.sort((a, b) => a.date.localeCompare(b.date) || (a.start ? 0 : 1) - (b.start ? 0 : 1));
  return events;
}
