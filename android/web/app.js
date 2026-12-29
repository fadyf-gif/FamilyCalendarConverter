import { readFile, selfCheck } from './readers.js';
import { span, toICS } from './ics.js';
import { findDuplicates, toCSV } from './tools.js';

const $ = (id) => document.getElementById(id);
const read = (key, fallback) => { try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; } };
const write = (key, value) => { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* storage full */ } };

// Same lists as the desktop app.
const CATEGORIES = ['School', 'Holidays', 'Sports', 'Medical appointments', 'Family', 'Activities', 'Other'];
const DEFAULT_CALENDARS = ['School calendar', 'Child 1 activities', 'Child 2 activities', 'Family appointments', 'Holidays'];
const TIME_ZONES = ['America/Toronto', 'America/New_York', 'America/Chicago', 'America/Denver', 'America/Vancouver',
  'America/Halifax', 'America/St_Johns', 'America/Winnipeg', 'America/Edmonton', 'America/Los_Angeles', 'Europe/London', 'UTC'];

let history = read('history', []);
let session = history[0] ?? null;          // the list being reviewed: { name, when, events }
let current = session?.events ?? [];
let undoSnapshot = null;
let busy = false;

const settings = () => ({
  staff: read('staff', []),
  prefix: read('prefix', 'Pharmacy Shift'),
  zone: read('timezone', ''),
  dateFormat: read('dateFormat', 'auto'),
  calendars: read('calendars', DEFAULT_CALENDARS),
  defaultCalendar: read('defaultCalendar', 'Family'),
});

function element(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

const option = (value, text = value) => element('option', { value, textContent: text });

function show(page) {
  for (const s of document.querySelectorAll('section')) s.hidden = s.id !== page;
  for (const b of document.querySelectorAll('nav button')) b.classList.toggle('on', b.dataset.page === page);
  if (page === 'review') renderEvents();
  if (page === 'home') renderHistory();
  if (page === 'export') renderExport();
  scrollTo(0, 0);
}

// ---- the list of events
function saveCurrent() {
  if (session) session.events = current;
  write('history', history);
}

function setEvents(list) {
  current = list;
  saveCurrent();
  renderEvents();
}

function renderHistory() {
  $('tip').hidden = settings().staff.length > 0;
  $('history').replaceChildren(...(history.length ? history.map((entry) => element('div', { className: 'item' },
    element('div', {}, entry.name, element('small', { textContent: `${entry.events.length} events • ${new Date(entry.when).toLocaleString()}` })),
    element('button', { textContent: 'Open', onclick: () => { session = entry; current = entry.events; undoSnapshot = null; show('review'); } }),
  )) : [element('p', { className: 'hint', textContent: 'Your processed files will appear here.' })]));
}

const needsReview = (e) => Boolean(e.note) || (e.confidence ?? 1) < 0.6;

function matches(e) {
  const query = $('search').value.trim().toLowerCase();
  const category = $('categoryFilter').value;
  const text = [e.title, e.location, e.description].join(' ').toLowerCase();
  return (!query || text.includes(query))
    && (!category || (e.category || 'Other') === category)
    && (!$('onlyReview').checked || needsReview(e));
}

const shown = () => current.filter(matches);
const filterActive = () => Boolean($('search').value.trim() || $('categoryFilter').value || $('onlyReview').checked);

function level(e) {
  const c = e.confidence ?? 1;
  if (c < 0.6) return ['low', `Low confidence (${Math.round(c * 100)}%)`];
  if (c < 0.8) return ['medium', `Medium confidence (${Math.round(c * 100)}%)`];
  if (e.note) return ['medium', ''];  // amber; the "Check:" line says why
  return ['', ''];
}

function when(e) {
  const day = (d) => new Date(`${d}T12:00`).toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' });
  // Several days only for all-day events; a night shift ending next morning shows its start day.
  const days = !e.start && e.endDate && e.endDate > e.date ? `${day(e.date)} – ${day(e.endDate)}` : day(e.date);
  return `${days} • ${e.start ? `${e.start}–${e.end || e.start}` : 'All day'}`;
}

function renderEvents() {
  const list = shown();
  $('summary').textContent = current.length
    ? `Showing ${list.length} of ${current.length} events • ${current.filter((e) => e.include).length} selected • ${current.filter(needsReview).length} need review`
    : '';
  $('events').replaceChildren(...(list.length ? list.map((e) => {
    const box = element('input', { type: 'checkbox', checked: e.include, onchange: () => { e.include = box.checked; saveCurrent(); count(); } });
    const [tone, label] = level(e);
    const details = [e.location, e.category || 'Other', e.calendar || settings().defaultCalendar].filter(Boolean).join(' • ');
    return element('div', { className: `item ${tone}` }, box,
      element('div', {}, e.title,
        element('small', { textContent: when(e) }),
        element('small', { textContent: details }),
        ...(label ? [element('small', { className: 'warn', textContent: label })] : []),
        ...(e.note ? [element('small', { className: 'warn', textContent: `Check: ${e.note}` })] : [])),
      element('button', { textContent: 'Edit', onclick: () => edit(e) }));
  }) : [element('p', { className: 'hint', textContent: current.length ? 'Nothing matches.' : 'No events yet. Choose a file on Home.' })]));
  $('undo').disabled = !undoSnapshot;
  count();
}

// What export and "Add to phone calendar" use: the approved events, optionally only those shown.
const chosen = () => ($('exportFiltered').checked ? shown() : current).filter((e) => e.include);

function count() {
  const n = chosen().length;
  for (const id of ['toCalendar', 'toCalendar2']) {
    $(id).textContent = `Add ${n} to phone calendar`;
    $(id).disabled = n === 0;
  }
  $('toFile').disabled = n === 0;
  $('toCsv').disabled = !current.length;
  $('exportCount').textContent = `${n} approved event${n === 1 ? '' : 's'} will be exported.`;
}

// ---- editing
function fillSelect(select, values, selected) {
  select.replaceChildren(...values.map((v) => option(v)));
  select.value = selected;
}

function edit(e, isNew = false) {
  const s = settings();
  $('eTitle').value = e.title;
  $('eDate').value = e.date;
  $('eEndDate').value = e.endDate && e.endDate !== e.date ? e.endDate : '';
  $('eAllDay').checked = !e.start;
  $('eStart').value = e.start || '';
  $('eEnd').value = e.end || '';
  $('eLocation').value = e.location || '';
  fillSelect($('eCategory'), CATEGORIES, e.category || 'Other');
  $('calendarNames').replaceChildren(...[s.defaultCalendar, ...s.calendars].map((c) => option(c)));
  $('eCalendar').value = e.calendar || s.defaultCalendar;
  $('eDescription').value = e.description || '';
  $('eInclude').checked = e.include !== false;
  $('eDelete').hidden = isNew;
  const toggle = () => { $('eStart').disabled = $('eEnd').disabled = $('eAllDay').checked; };
  $('eAllDay').onchange = toggle;
  toggle();
  $('editor').returnValue = '';
  $('editor').onclose = () => {
    const answer = $('editor').returnValue;
    if (answer === 'delete') {
      undoSnapshot = [...current];
      setEvents(current.filter((x) => x !== e));
      return;
    }
    if (answer !== 'ok') return;
    const allDay = $('eAllDay').checked || !$('eStart').value;
    Object.assign(e, {
      title: $('eTitle').value.trim() || e.title,
      date: $('eDate').value,
      start: allDay ? '' : $('eStart').value,
      end: allDay ? '' : $('eEnd').value || $('eStart').value,
      location: $('eLocation').value.trim(),
      category: $('eCategory').value,
      calendar: $('eCalendar').value.trim() || s.defaultCalendar,
      description: $('eDescription').value.trim(),
      include: $('eInclude').checked,
      note: '',
      confidence: 1,   // the user has checked it
    });
    const end = $('eEndDate').value;
    e.endDate = end && end > e.date ? end : e.date;
    if (!allDay) e.endDate = span({ ...e, endDate: e.endDate }).endDate;
    if (isNew) current.push(e);
    current.sort((a, b) => `${a.date}T${a.start}`.localeCompare(`${b.date}T${b.start}`));
    saveCurrent();
    renderEvents();
  };
  $('editor').showModal();
}

function addEvent() {
  if (!session) {
    session = { name: 'Events added by hand', when: Date.now(), events: current };
    history = [session, ...history].slice(0, 10);
  }
  const today = new Date().toISOString().slice(0, 10);
  edit({
    id: crypto.randomUUID(), title: 'New event', date: today, endDate: today, start: '', end: '',
    include: true, category: 'Other', calendar: settings().defaultCalendar, confidence: 1, note: '',
  }, true);
}

// ---- bulk actions (same rules as the desktop)
function deleteShown() {
  if (!filterActive()) {
    alert('Type a name in Search (or choose a category) so the list shows only the events you want to delete. To delete one event, open it with Edit.');
    return;
  }
  const remove = shown();
  if (!remove.length) { alert('No events match the current filter.'); return; }
  if (!confirm(`Delete the ${remove.length} event(s) currently shown?\n\nYou can undo this with Undo.`)) return;
  undoSnapshot = [...current];
  setEvents(current.filter((e) => !remove.includes(e)));
}

function keepShown() {
  if (!filterActive()) {
    alert('Type a name in Search (or choose a category) so the list shows only the events you want to keep, then press this button.');
    return;
  }
  const keep = shown();
  const remove = current.length - keep.length;
  if (!keep.length) { alert('No events match the current filter, so nothing was deleted.'); return; }
  if (!remove) { alert('Every event already matches the current filter.'); return; }
  if (!confirm(`Keep the ${keep.length} event(s) shown and delete the other ${remove} event(s)?\n\nYou can undo this with Undo.`)) return;
  undoSnapshot = [...current];
  setEvents(keep);
}

function undo() {
  if (!undoSnapshot) return;
  const restored = undoSnapshot;
  undoSnapshot = null;
  setEvents(restored);
}

function checkDuplicates() {
  const groups = findDuplicates(current);
  if (!groups.length) { alert('No likely duplicate events were found.'); return; }
  const removed = new Set();
  for (const group of groups) {
    const titles = group.duplicates.map((e) => e.title).join(', ');
    if (confirm(`Keep "${group.primary.title}" and remove ${group.duplicates.length} similar event(s)?\n\n${titles}`)) {
      group.duplicates.forEach((e) => removed.add(e));
    }
  }
  if (removed.size) {
    undoSnapshot = [...current];
    setEvents(current.filter((e) => !removed.has(e)));
  }
}

// ---- reading files
function cleanError(error) {
  return String(error?.message || error).trim()
    .replace(/^Traceback[\s\S]*?\n(?=\w*(Error|Exception):)/, '').replace(/^ValueError: /, '').slice(-600);
}

async function extract(files) {
  if (busy || !files.length) return;
  let append = false;
  if (current.length) {
    append = confirm(`Add the events from ${files.length === 1 ? files[0].name : `${files.length} files`} to the ${current.length} events you are reviewing?\n\nOK adds them to this list. Cancel starts a new list.`);
  }
  busy = true;
  $('drop').disabled = true; $('busy').hidden = false; $('progress').removeAttribute('value');
  window.Android?.keepAwake(true);
  const found = [];
  const problems = [];
  const s = settings();
  try {
    for (const [index, file] of files.entries()) {
      const label = files.length > 1 ? `File ${index + 1} of ${files.length}: ` : '';
      $('status').textContent = `${label}Preparing…`;
      try {
        // Take a copy first: some phone file providers only allow a file to be read straight away.
        const copy = new File([await file.arrayBuffer()], file.name, { type: file.type });
        const events = await readFile(copy, {
          staff: s.staff, prefix: s.prefix, dateFormat: s.dateFormat,
          status: (text) => { $('status').textContent = label + text; $('progress').removeAttribute('value'); },
          progress: (p) => { $('progress').value = p; return new Promise((r) => setTimeout(r)); },
        });
        if (!events.length) throw new Error('The file was opened, but no dated events were found in it.');
        found.push(...events.map((e) => ({
          ...e, id: crypto.randomUUID(), include: true, source: file.name,
          category: e.category || 'Other', calendar: e.calendar || s.defaultCalendar,
        })));
      } catch (error) {
        problems.push(`${file.name}: ${cleanError(error)}`);
      }
    }
    if (found.length) {
      const name = files.length === 1 ? files[0].name : `${files.length} files`;
      if (append && session) {
        current = [...current, ...found];
        session.name = `${session.name} + ${name}`;
        session.when = Date.now();
      } else {
        current = found;
        session = { name, when: Date.now(), events: current };
        history = [session, ...history].slice(0, 10);
      }
      undoSnapshot = null;
      saveCurrent();
      $('search').value = ''; $('categoryFilter').value = ''; $('onlyReview').checked = false;
      show('review');
      const check = found.filter(needsReview).length;
      const parts = [`${found.length} events were found.`];
      if (check) parts.push(`${check} are marked for checking (shown in amber or red). Tick "Needs review" to see just those.`);
      if (problems.length) parts.push(`These files could not be read:\n${problems.join('\n')}`);
      if (check || problems.length) alert(parts.join('\n\n'));
    } else if (problems.length) {
      alert(`Could not read ${problems.length === 1 ? 'the file' : 'any of the files'}\n\n${problems.join('\n\n')}`);
    }
  } finally {
    busy = false;
    $('drop').disabled = false; $('busy').hidden = true;
    window.Android?.keepAwake(false);
  }
}

// ---- export
function renderExport() {
  const s = settings();
  const names = [...new Set([s.defaultCalendar, ...s.calendars, ...current.map((e) => e.calendar).filter(Boolean)])];
  const previous = $('exportMode').value || 'combined';
  $('exportMode').replaceChildren(option('combined', 'One combined calendar'),
    ...names.map((n) => option(`only:${n}`, n)), option('separate', 'Separate file for each calendar'));
  $('exportMode').value = [...$('exportMode').options].some((o) => o.value === previous) ? previous : 'combined';
  count();
}

const safeName = (name) => name.replace(/[^\p{L}\p{N}]+/gu, '_').replace(/^_+|_+$/g, '') || 'calendar';

function exportFiles() {
  const s = settings();
  const events = chosen();
  const options = { combine: $('combineWeekly').checked, zone: s.zone };
  const calendarOf = (e) => e.calendar || s.defaultCalendar;
  const mode = $('exportMode').value;
  if (mode === 'separate') {
    const names = [...new Set(events.map(calendarOf))].sort();
    return names.map((name) => ({
      name: `${safeName(name)}.ics`, mime: 'text/calendar',
      text: toICS(events.filter((e) => calendarOf(e) === name), { ...options, calendarName: name }),
    }));
  }
  if (mode.startsWith('only:')) {
    const name = mode.slice(5);
    const subset = events.filter((e) => calendarOf(e) === name);
    if (!subset.length) return [];
    return [{ name: `${safeName(name)}.ics`, mime: 'text/calendar', text: toICS(subset, { ...options, calendarName: name }) }];
  }
  return [{ name: `${safeName(s.defaultCalendar)}.ics`, mime: 'text/calendar', text: toICS(events, { ...options, calendarName: s.defaultCalendar }) }];
}

function save(files) {
  if (!files.length) { alert('No approved events belong to that calendar.'); return; }
  if (window.Android?.saveFiles) { window.Android.saveFiles(JSON.stringify(files)); return; }
  for (const f of files) {
    element('a', { href: URL.createObjectURL(new Blob([f.text], { type: f.mime })), download: f.name }).click();
  }
}

function addToPhone() {
  if (!window.Android) { alert('Only available in the Android app.'); return; }
  window.Android.listCalendars();
}

// ---- calendar and files (the Android side calls these back)
window.onCalendars = (list) => {
  if (!list.length) { alert('No calendar that can be written to was found. Use "Save .ics" instead.'); return; }
  $('calendars').replaceChildren(...list.map((c) => element('button', {
    textContent: `${c.name} (${c.account})`,
    onclick: () => {
      $('picker').close();
      const zone = settings().zone;
      const events = chosen().map((e) => {
        const s = span(e);
        return { title: e.title, date: e.date, start: e.start, endDate: s.endDate, end: s.allDay ? '' : s.end, location: e.location || '', description: e.description || '', rrule: e.rrule || '', zone };
      });
      window.Android.addEvents(String(c.id), JSON.stringify(events));
    },
  })));
  $('picker').showModal();
};
window.onMessage = (text) => alert(text);

// ---- settings
function loadSettings() {
  const s = settings();
  $('staff').value = s.staff.join(', ');
  $('prefix').value = s.prefix;
  $('timezone').replaceChildren(option('', "This phone's time zone"), ...TIME_ZONES.map((z) => option(z, z.replace(/_/g, ' '))));
  $('timezone').value = s.zone;
  $('dateFormat').value = s.dateFormat;
  $('calendarList').value = s.calendars.join('\n');
  $('defaultCalendar').value = s.defaultCalendar;
  $('combineWeekly').checked = read('combineWeekly', true);
}

$('save').onclick = () => {
  write('staff', $('staff').value.split(',').map((n) => n.trim()).filter(Boolean));
  write('prefix', $('prefix').value.trim());
  write('timezone', $('timezone').value);
  write('dateFormat', $('dateFormat').value);
  write('calendars', $('calendarList').value.split('\n').map((n) => n.trim()).filter(Boolean));
  write('defaultCalendar', $('defaultCalendar').value.trim() || 'Family');
  alert('Settings saved.');
};

// ---- wiring
$('categoryFilter').append(...CATEGORIES.map((c) => option(c)));
$('toCalendar').onclick = $('toCalendar2').onclick = addToPhone;
$('toFile').onclick = () => save(exportFiles());
$('toCsv').onclick = () => {
  const events = $('exportFiltered').checked ? shown() : current;
  save([{ name: 'family_calendar_converter_backup.csv', mime: 'text/csv', text: toCSV(events, settings().defaultCalendar) }]);
};
$('goExport').onclick = () => show('export');
$('exportFiltered').onchange = count;
$('combineWeekly').onchange = () => write('combineWeekly', $('combineWeekly').checked);
$('closePicker').onclick = () => $('picker').close();
$('drop').onclick = () => { $('file').value = ''; $('file').click(); };
$('file').onchange = () => extract([...$('file').files]);
$('search').oninput = $('onlyReview').onchange = $('categoryFilter').onchange = renderEvents;
$('all').onclick = () => { shown().forEach((e) => { e.include = true; }); saveCurrent(); renderEvents(); };
$('none').onclick = () => { shown().forEach((e) => { e.include = false; }); saveCurrent(); renderEvents(); };
$('add').onclick = addEvent;
$('duplicates').onclick = checkDuplicates;
$('deleteShown').onclick = deleteShown;
$('keepShown').onclick = keepShown;
$('undo').onclick = undo;
$('check').onclick = async () => {
  $('check').disabled = true;
  const lines = new Map();
  await selfCheck((name, result) => {
    lines.set(name, result ?? 'checking…');
    $('checks').replaceChildren(...[...lines].map(([n, r]) => element('p', { textContent: `${n}: ${r}` })));
  });
  $('check').disabled = false;
};
for (const b of document.querySelectorAll('nav button')) b.onclick = () => show(b.dataset.page);
loadSettings();
renderHistory();
