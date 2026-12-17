import { readFile, selfCheck } from './readers.js';
import { span, toICS } from './ics.js';

const $ = (id) => document.getElementById(id);
const read = (key, fallback) => { try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; } };
const write = (key, value) => { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* storage full */ } };

let history = read('history', []);
let current = history[0]?.events ?? [];
let busy = false;

function element(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

function show(page) {
  for (const s of document.querySelectorAll('section')) s.hidden = s.id !== page;
  for (const b of document.querySelectorAll('nav button')) b.classList.toggle('on', b.dataset.page === page);
  if (page === 'review') renderEvents();
  if (page === 'home') renderHistory();
  scrollTo(0, 0);
}

function renderHistory() {
  $('tip').hidden = read('staff', []).length > 0;
  $('history').replaceChildren(...(history.length ? history.map((entry) => element('div', { className: 'item' },
    element('div', {}, entry.name, element('small', { textContent: `${entry.events.length} events • ${new Date(entry.when).toLocaleString()}` })),
    element('button', { textContent: 'Open', onclick: () => { current = entry.events; show('review'); } }),
  )) : [element('p', { className: 'hint', textContent: 'Your processed files will appear here.' })]));
}

function shown() {
  const query = $('search').value.trim().toLowerCase();
  return current.filter((e) => e.title.toLowerCase().includes(query) && (!$('onlyReview').checked || e.note || (e.confidence ?? 1) < 0.6));
}

const saveCurrent = () => write('history', history);

function renderEvents() {
  const list = shown();
  $('events').replaceChildren(...(list.length ? list.map((e) => {
    const box = element('input', { type: 'checkbox', checked: e.include, onchange: () => { e.include = box.checked; saveCurrent(); count(); } });
    const day = new Date(`${e.date}T12:00`).toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' });
    return element('div', { className: 'item' }, box,
      element('div', {}, e.title,
        element('small', { textContent: `${day} • ${e.start ? `${e.start}–${e.end}` : 'All day'}` }),
        ...(e.note ? [element('small', { className: 'warn', textContent: `Check: ${e.note}` })] : []),
        ...((e.confidence ?? 1) < 0.6 && !e.note ? [element('small', { className: 'warn', textContent: 'Check: low confidence, compare with the original' })] : [])),
      element('button', { textContent: 'Edit', onclick: () => edit(e) }));
  }) : [element('p', { className: 'hint', textContent: current.length ? 'Nothing matches.' : 'No events yet. Choose a file on Home.' })]));
  count();
}

const chosen = () => shown().filter((e) => e.include);

function count() {
  const n = chosen().length;
  $('toCalendar').textContent = `Add ${n} to phone calendar`;
  $('toCalendar').disabled = $('toFile').disabled = n === 0;
}

function edit(e) {
  $('eTitle').value = e.title; $('eDate').value = e.date; $('eStart').value = e.start; $('eEnd').value = e.end;
  $('editor').returnValue = '';
  $('editor').onclose = () => {
    if ($('editor').returnValue !== 'ok') return;
    Object.assign(e, { title: $('eTitle').value.trim() || e.title, date: $('eDate').value, start: $('eStart').value, end: $('eStart').value ? $('eEnd').value || $('eStart').value : '', note: '', confidence: 1 });
    e.endDate = e.date;
    e.endDate = span(e).allDay ? e.date : span(e).endDate;
    saveCurrent(); renderEvents();
  };
  $('editor').showModal();
}

async function extract(file) {
  if (busy) return;
  busy = true;
  $('drop').disabled = true; $('busy').hidden = false; $('progress').removeAttribute('value');
  $('status').textContent = 'Preparing…';
  window.Android?.keepAwake(true);
  try {
    // Take a copy first: some phone file providers only allow a file to be read straight away.
    const copy = new File([await file.arrayBuffer()], file.name, { type: file.type });
    const found = await readFile(copy, {
      staff: read('staff', []), prefix: read('prefix', 'Pharmacy Shift'),
      status: (text) => { $('status').textContent = text; $('progress').removeAttribute('value'); },
      progress: (p) => { $('progress').value = p; return new Promise((r) => setTimeout(r)); },
    });
    if (!found.length) throw new Error('The file was opened, but no dated events were found in it.');
    current = found.map((e) => ({ ...e, id: crypto.randomUUID(), include: true }));
    history = [{ name: file.name, when: Date.now(), events: current }, ...history].slice(0, 10);
    saveCurrent();
    $('search').value = ''; $('onlyReview').checked = false;
    show('review');
  } catch (error) {
    alert(`Could not read ${file.name}\n\n${String(error?.message || error).trim().replace(/^Traceback[\s\S]*?\n(?=\w*(Error|Exception):)/, '').replace(/^ValueError: /, '').slice(-600)}`);
  } finally {
    busy = false;
    $('drop').disabled = false; $('busy').hidden = true;
    window.Android?.keepAwake(false);
  }
}

// ---- calendar and files (the Android side calls these back)
window.onCalendars = (list) => {
  if (!list.length) { alert('No calendar that can be written to was found. Use "Save .ics" instead.'); return; }
  $('calendars').replaceChildren(...list.map((c) => element('button', {
    textContent: `${c.name} (${c.account})`,
    onclick: () => {
      $('picker').close();
      const events = chosen().map((e) => {
        const s = span(e);
        return { title: e.title, date: e.date, start: e.start, endDate: s.endDate, end: s.allDay ? '' : s.end, location: e.location || '', description: e.description || '', rrule: e.rrule || '' };
      });
      window.Android.addEvents(String(c.id), JSON.stringify(events));
    },
  })));
  $('picker').showModal();
};
window.onMessage = (text) => alert(text);

$('toCalendar').onclick = () => (window.Android ? window.Android.listCalendars() : alert('Only available in the Android app.'));
$('toFile').onclick = () => {
  const text = toICS(chosen());
  if (window.Android) { window.Android.saveFile('schedule.ics', text); return; }
  element('a', { href: URL.createObjectURL(new Blob([text], { type: 'text/calendar' })), download: 'schedule.ics' }).click();
};
$('closePicker').onclick = () => $('picker').close();
$('drop').onclick = () => { $('file').value = ''; $('file').click(); };
$('file').onchange = () => { const [file] = $('file').files; if (file) extract(file); };
$('search').oninput = $('onlyReview').onchange = renderEvents;
$('all').onclick = () => { shown().forEach((e) => { e.include = true; }); saveCurrent(); renderEvents(); };
$('none').onclick = () => { shown().forEach((e) => { e.include = false; }); saveCurrent(); renderEvents(); };
$('staff').value = read('staff', []).join(', ');
$('prefix').value = read('prefix', 'Pharmacy Shift');
$('save').onclick = () => {
  write('staff', $('staff').value.split(',').map((n) => n.trim()).filter(Boolean));
  write('prefix', $('prefix').value.trim());
  alert('Settings saved.');
};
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
renderHistory();
