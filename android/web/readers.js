// Reads every supported file type and returns events. Heavy parts load on first use.
import { fromRGBA, resize } from './image.js';
import { readSchedule } from './grid.js';
import * as paddle from './ocr.js';
import * as XLSX from './vendor/xlsx.mjs';

const PY_FILES = {
  'app/__init__.py': '', 'app/extraction/__init__.py': '', 'app/models.py': 'models.py',
  'app/extraction/date_parser.py': 'date_parser.py', 'app/extraction/event_extractor.py': 'event_extractor.py',
  'app/extraction/document_reader.py': 'document_reader.py', 'mobile.py': 'mobile.py',
};
const once = (make) => { let value; return () => { value ??= make(); value.catch(() => { value = undefined; }); return value; }; };
const url = (path) => new URL(path, import.meta.url).href;

const python = once(async () => {
  const { loadPyodide } = await import('./vendor/pyodide/pyodide.mjs');
  const py = await loadPyodide({ indexURL: url('./vendor/pyodide/') });
  py.FS.mkdirTree('/mobile/app/extraction');
  for (const [target, source] of Object.entries(PY_FILES)) {
    const text = source ? await (await fetch(url(`./py/${source}`))).text() : '';
    py.FS.writeFile(`/mobile/${target}`, text);
  }
  py.runPython('import sys; sys.path.insert(0, "/mobile")');
  return { py, mobile: py.pyimport('mobile') };
});

const tesseract = once(async () => {
  const { default: T } = await import('./vendor/tesseract/tesseract.esm.min.js');
  return T.createWorker('eng', 1, {
    workerPath: url('./vendor/tesseract/worker.min.js'), corePath: url('./vendor/tesseract'),
    langPath: url('./vendor/tesseract'), gzip: false, workerBlobURL: false, cacheMethod: 'none',
  });
});

// "auto", "month_day" or "day_month", as in Settings; set by readFile for each file.
let dateFormat = 'auto';

async function toEvents(pages, name) {
  const { py, mobile } = await python();
  const list = py.toPy(pages);
  const result = mobile.events(list, name, dateFormat);
  const events = result.toJs({ dict_converter: Object.fromEntries });
  list.destroy(); result.destroy();
  return events;
}

async function pagesFrom(method, ...args) {
  const { py, mobile } = await python();
  const converted = args.map((a) => (typeof a === 'string' ? a : py.toPy(a)));
  const result = mobile[method](...converted);
  const value = result?.toJs ? result.toJs() : result;
  result?.destroy?.();
  return value;
}

function canvasOf(width, height) {
  return Object.assign(document.createElement('canvas'), { width: Math.max(1, Math.round(width)), height: Math.max(1, Math.round(height)) });
}
const context = (canvas) => canvas.getContext('2d', { willReadFrequently: true });

// The prepared picture the general photo reader works on, as the desktop does:
// grey, contrast stretched, enlarged to about 3600 px.
function scanOf(canvas, status) {
  const factor = Math.min(3, Math.max(1, 3600 / Math.max(canvas.width, canvas.height)));
  const gray = canvasOf(canvas.width * factor, canvas.height * factor);
  context(gray).drawImage(canvas, 0, 0, gray.width, gray.height);
  const image = context(gray).getImageData(0, 0, gray.width, gray.height);
  const d = image.data;
  let low = 255, high = 0;
  for (let i = 0; i < d.length; i += 4) {
    const v = Math.round((d[i] * 299 + d[i + 1] * 587 + d[i + 2] * 114) / 1000);
    d[i] = v; low = Math.min(low, v); high = Math.max(high, v);
  }
  for (let i = 0; i < d.length; i += 4) d[i] = d[i + 1] = d[i + 2] = ((d[i] - low) * 255) / Math.max(1, high - low);
  context(gray).putImageData(image, 0, 0);

  let passes = 0;
  const cache = new Map();
  async function run(psm, scale = 1, threshold = 0, top = 0, bottom = 0) {
    const key = [psm, scale, threshold, top, bottom].join();
    if (cache.has(key)) return cache.get(key);
    const height = (bottom || gray.height) - top;
    const cap = Math.min(scale, 5200 / Math.max(gray.width, height));
    const picture = canvasOf(gray.width * cap, height * cap);
    context(picture).drawImage(gray, 0, top, gray.width, height, 0, 0, picture.width, picture.height);
    if (threshold) {
      const part = context(picture).getImageData(0, 0, picture.width, picture.height);
      for (let i = 0; i < part.data.length; i += 4) part.data[i] = part.data[i + 1] = part.data[i + 2] = part.data[i] > threshold ? 255 : 0;
      context(picture).putImageData(part, 0, 0);
    }
    status(`Reading the picture (pass ${++passes})…`);
    const worker = await tesseract();
    await worker.setParameters({ tessedit_pageseg_mode: String(psm) });
    const { data } = await worker.recognize(picture);
    const stretch = scale / cap;
    const result = {
      text: data.text,
      words: data.words.filter((w) => w.confidence >= 0 && w.text.trim())
        .map((w) => [w.bbox.x0 * stretch, w.bbox.y0 * stretch, w.bbox.x1 * stretch, w.bbox.y1 * stretch, w.text]),
    };
    cache.set(key, result);
    return result;
  }
  return {
    width: gray.width,
    height: gray.height,
    text: async (psm) => (await run(psm)).text,
    words: async (...args) => (await run(...args)).words,
    pixels: () => {
      const colour = canvasOf(gray.width, gray.height);
      context(colour).drawImage(canvas, 0, 0, colour.width, colour.height);
      return context(colour).getImageData(0, 0, colour.width, colour.height).data;
    },
  };
}

// Angle (degrees) that makes a tilted photo's text rows horizontal; 0 when already straight.
// Same method as skew_angle() in the desktop reader: the row-by-row count of dark
// pixels has its sharpest peaks when the page is level.
export function skewAngle(canvas, limit = 6) {
  const scale = Math.min(1, 1000 / Math.max(canvas.width, canvas.height));
  const w = Math.max(1, Math.round(canvas.width * scale));
  const h = Math.max(1, Math.round(canvas.height * scale));
  const small = canvasOf(w, h);
  context(small).drawImage(canvas, 0, 0, w, h);
  const data = context(small).getImageData(0, 0, w, h).data;
  let sum = 0;
  const gray = new Uint8Array(w * h);
  for (let i = 0; i < gray.length; i++) {
    gray[i] = (data[i * 4] * 299 + data[i * 4 + 1] * 587 + data[i * 4 + 2] * 114) / 1000;
    sum += gray[i];
  }
  const threshold = Math.min(sum / gray.length - 30, 160);
  const ink = canvasOf(w, h);
  const inkData = context(ink).createImageData(w, h);
  let dark = 0;
  for (let i = 0; i < gray.length; i++) {
    const on = gray[i] < threshold;
    dark += on;
    inkData.data[i * 4 + 3] = on ? 255 : 0;  // ink is opaque, paper transparent
  }
  if (dark / gray.length < 0.002) return 0;
  context(ink).putImageData(inkData, 0, 0);

  const work = canvasOf(w, h);
  const sharpness = (angle) => {
    const c = context(work);
    c.setTransform(1, 0, 0, 1, 0, 0);
    c.clearRect(0, 0, w, h);
    c.imageSmoothingEnabled = false;
    c.translate(w / 2, h / 2);
    c.rotate((-angle * Math.PI) / 180);  // positive = counter-clockwise, as in PIL
    c.drawImage(ink, -w / 2, -h / 2);
    const pixels = c.getImageData(0, 0, w, h).data;
    let previous = 0, total = 0;
    for (let y = 0; y < h; y++) {
      let row = 0;
      for (let x = 0; x < w; x++) row += pixels[(y * w + x) * 4 + 3] > 127;
      if (y) total += (row - previous) ** 2;
      previous = row;
    }
    return total;
  };
  const best = (from, to, step) => {
    let top = from, score = -1;
    for (let a = from; a <= to + 1e-9; a += step) {
      const s = sharpness(a);
      if (s > score) { score = s; top = a; }
    }
    return top;
  };
  const coarse = best(-limit, limit, 0.25);
  const fine = best(coarse - 0.25, coarse + 0.25, 0.05);
  return Math.abs(fine) >= 0.3 ? Math.round(fine * 100) / 100 : 0;
}

// A copy of the picture turned by the measured angle, on a white background.
function straighten(canvas) {
  let angle = 0;
  try { angle = skewAngle(canvas); } catch { return canvas; }
  if (!angle) return canvas;
  const r = (angle * Math.PI) / 180;
  const w = Math.ceil(Math.abs(canvas.width * Math.cos(r)) + Math.abs(canvas.height * Math.sin(r)));
  const h = Math.ceil(Math.abs(canvas.width * Math.sin(r)) + Math.abs(canvas.height * Math.cos(r)));
  const out = canvasOf(w, h);
  const c = context(out);
  c.fillStyle = '#fff';
  c.fillRect(0, 0, w, h);
  c.translate(w / 2, h / 2);
  c.rotate(-r);
  c.drawImage(canvas, -canvas.width / 2, -canvas.height / 2);
  return out;
}

// One picture (photo, screenshot or scanned page): ruled staff grid first, then the general reader.
async function readPicture(canvas, name, options) {
  const { status, progress } = options;
  let problem = null;
  status('Straightening the picture…');
  canvas = straighten(canvas);
  try {
    status('Looking for a staff schedule grid…');
    let image = fromRGBA(context(canvas).getImageData(0, 0, canvas.width, canvas.height));
    if (image.w < 1400) image = resize(image, 1400, Math.round((image.h * 1400) / image.w), 'lanczos');
    const found = await readSchedule(image, paddle.recognize, { staff: options.staff, prefix: options.prefix, progress });
    if (found) return found;
  } catch (error) {
    problem = error;
  }
  try {
    const { mobile } = await python();
    const page = await mobile.photo_page(scanOf(canvas, status));
    return await toEvents([page], name);
  } catch (error) {
    if (problem) error.message += `\nGrid reader: ${problem.message}`;
    throw error;
  }
}

async function readImage(file, options) {
  let bitmap;
  try {
    bitmap = await createImageBitmap(file, { imageOrientation: 'from-image' });
  } catch {
    throw new Error('This picture format cannot be opened (HEIC and TIFF are not supported). Use a JPG, PNG or screenshot.');
  }
  const scale = Math.min(1, 2400 / bitmap.width, 4000 / bitmap.height);
  const canvas = canvasOf(bitmap.width * scale, bitmap.height * scale);
  context(canvas).drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  return readPicture(canvas, file.name, options);
}

// pdf.js gives text runs; rebuild words and lines from their positions.
function pdfText(items, viewport) {
  const words = [], lines = [];
  let line = null;
  for (const item of items) {
    if (!item.str?.trim()) continue;
    const [x, y] = viewport.convertToViewportPoint(item.transform[4], item.transform[5]);
    const height = item.height || Math.abs(item.transform[3]);
    const step = item.width / item.str.length;
    for (const m of item.str.matchAll(/\S+/g)) {
      words.push([x + m.index * step, y - height, x + (m.index + m[0].length) * step, y + height * 0.2, m[0]]);
    }
    if (line && Math.abs(y - line.y) < height * 0.5 && x - line.end < height * 1.2 && x >= line.end - height) {
      line.text += (x - line.end > height * 0.15 ? ' ' : '') + item.str;
      line.end = x + item.width;
    } else {
      line = { y, end: x + item.width, text: item.str };
      lines.push(line);
    }
  }
  return { words, text: lines.map((l) => l.text.trim()).join('\n') };
}

async function loadPdf() {
  const pdf = await import('./vendor/pdf.min.mjs');
  await import('./vendor/pdf.worker.min.mjs'); // runs in the page, so no separate worker has to start
  return pdf;
}

async function readPdf(file, options) {
  const pdf = await loadPdf();
  const doc = await pdf.getDocument({ data: await file.arrayBuffer() }).promise;
  const events = [], pages = [];
  for (let n = 1; n <= doc.numPages; n++) {
    options.status(`Reading page ${n} of ${doc.numPages}…`);
    const page = await doc.getPage(n);
    const viewport = page.getViewport({ scale: 1 });
    const { words, text } = pdfText((await page.getTextContent()).items, viewport);
    if (text.trim()) {
      pages.push((await pagesFrom('pdf_calendar', words, viewport.width, viewport.height)) || text);
      continue;
    }
    const zoomed = page.getViewport({ scale: 2000 / viewport.width });
    const canvas = canvasOf(zoomed.width, zoomed.height);
    await page.render({ canvasContext: context(canvas), viewport: zoomed }).promise;
    events.push(...await readPicture(canvas, file.name, options));
  }
  if (pages.length) events.push(...await toEvents(pages, file.name));
  return events;
}

// Excel cells as the desktop sees them: dates become "2026-06-14 00:00:00".
function cellText(cell) {
  if (!cell || cell.v === undefined) return '';
  if (cell.t === 'n' && cell.z && XLSX.SSF.is_date(String(cell.z))) {
    const iso = new Date(Math.round((cell.v - 25569) * 86400) * 1000).toISOString();
    return cell.v < 1 ? iso.slice(11, 19) : `${iso.slice(0, 10)} ${iso.slice(11, 19)}`;
  }
  return String(cell.v);
}

function sheetRows(workbook) {
  return workbook.SheetNames.map((name) => {
    const sheet = workbook.Sheets[name];
    if (!sheet['!ref']) return [name, []];
    const range = XLSX.utils.decode_range(sheet['!ref']);
    const rows = [];
    for (let r = 0; r <= range.e.r; r++) {
      const row = [];
      for (let c = 0; c <= range.e.c; c++) row.push(cellText(sheet[XLSX.utils.encode_cell({ r, c })]));
      rows.push(row);
    }
    return [name, rows];
  });
}

async function kindOf(file) {
  const extension = (/\.([a-z0-9]+)$/i.exec(file.name)?.[1] || '').toLowerCase();
  if (['pdf', 'docx', 'xlsx', 'xls', 'csv'].includes(extension)) return extension;
  const head = new Uint8Array(await file.slice(0, 4).arrayBuffer());
  if (String.fromCharCode(...head) === '%PDF') return 'pdf';
  if (/wordprocessingml/.test(file.type)) return 'docx';
  if (/spreadsheet|excel/.test(file.type)) return 'xlsx';
  if (/csv/.test(file.type)) return 'csv';
  if (extension === 'doc') throw new Error('Old .doc files are not supported. Save it as .docx first.');
  return 'image';
}

export async function readFile(file, options) {
  dateFormat = options.dateFormat || 'auto';
  const kind = await kindOf(file);
  options.status('Preparing…');
  if (kind === 'image') return readImage(file, options);
  if (kind === 'pdf') return readPdf(file, options);
  let pages;
  if (kind === 'docx') pages = await pagesFrom('docx_pages', new Uint8Array(await file.arrayBuffer()));
  else if (kind === 'csv') pages = await pagesFrom('csv_pages', await file.text());
  else {
    const workbook = XLSX.read(new Uint8Array(await file.arrayBuffer()), { type: 'array', cellNF: true });
    pages = await pagesFrom('sheet_pages', sheetRows(workbook));
  }
  return toEvents(pages, file.name);
}

// One line per part of the app, so a phone-only fault can be named exactly.
export async function selfCheck(report) {
  const sample = canvasOf(420, 48);
  const draw = context(sample);
  draw.fillStyle = '#fff'; draw.fillRect(0, 0, 420, 48);
  draw.fillStyle = '#000'; draw.font = '32px sans-serif'; draw.fillText('Meeting 0800-1600', 8, 36);
  const expect = (text) => { if (!/Meeting/i.test(text)) throw new Error(`read "${text.trim()}"`); };
  const checks = {
    'Document reader (Word, Excel, CSV)': async () => {
      const events = await toEvents(await pagesFrom('csv_pages', 'Date,Event\n2026-06-14,Meeting'), 'check.csv');
      if (events.length !== 1) throw new Error(`${events.length} events instead of 1`);
    },
    'PDF reader': loadPdf,
    'Staff grid reader': async () => expect((await paddle.recognize(fromRGBA(draw.getImageData(0, 0, 420, 48))))[0]),
    'Photo text reader': async () => expect((await (await tesseract()).recognize(sample)).data.text),
  };
  for (const [name, check] of Object.entries(checks)) {
    report(name, null);
    try { await check(); report(name, 'OK'); } catch (error) { report(name, `FAILED: ${error?.message || error}`); }
  }
}
