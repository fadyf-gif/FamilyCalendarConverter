// Small image toolkit that mirrors the Pillow operations of the desktop reader.
// An image is {w, h, d} with d = RGB bytes.
export const make = (w, h) => ({ w, h, d: new Uint8ClampedArray(w * h * 3) });

const sinc = (x) => (x === 0 ? 1 : Math.sin(Math.PI * x) / (Math.PI * x));
const FILTERS = {
  box: [0.5, (x) => (x > -0.5 && x <= 0.5 ? 1 : 0)],
  bicubic: [2, (x) => {
    x = Math.abs(x);
    if (x < 1) return (1.5 * x - 2.5) * x * x + 1;
    return x < 2 ? (((x - 5) * x + 8) * x - 4) * -0.5 : 0;
  }],
  lanczos: [3, (x) => (x > -3 && x < 3 ? sinc(x) * sinc(x / 3) : 0)],
};

function weights(from, to, name) {
  const [support, f] = FILTERS[name];
  const scale = from / to, fs = Math.max(scale, 1), out = [];
  for (let i = 0; i < to; i++) {
    const center = (i + 0.5) * scale;
    const lo = Math.max(Math.floor(center - support * fs + 0.5), 0);
    const hi = Math.min(Math.floor(center + support * fs + 0.5), from);
    const k = [];
    let sum = 0;
    for (let j = lo; j < hi; j++) { const v = f((j - center + 0.5) / fs); k.push(v); sum += v; }
    out.push([lo, k.map((v) => v / (sum || 1))]);
  }
  return out;
}

function pass(img, size, horizontal, table) {
  const out = horizontal ? make(size, img.h) : make(img.w, size);
  const lines = horizontal ? img.h : img.w;
  const inStep = horizontal ? 3 : img.w * 3, outStep = horizontal ? 3 : out.w * 3;
  for (let n = 0; n < lines; n++) {
    const inBase = horizontal ? n * img.w * 3 : n * 3;
    const outBase = horizontal ? n * out.w * 3 : n * 3;
    for (let i = 0; i < size; i++) {
      const [lo, k] = table[i];
      for (let c = 0; c < 3; c++) {
        let sum = 0;
        for (let j = 0; j < k.length; j++) sum += img.d[inBase + (lo + j) * inStep + c] * k[j];
        out.d[outBase + i * outStep + c] = sum;
      }
    }
  }
  return out;
}

export function resize(img, w, h, filter) {
  let out = img;
  if (w !== out.w) out = pass(out, w, true, weights(out.w, w, filter));
  if (h !== out.h) out = pass(out, h, false, weights(out.h, h, filter));
  return out;
}

export function blur(img, sigma) {
  const r = Math.max(1, Math.ceil(sigma * 3)), k = [];
  for (let i = -r; i <= r; i++) k.push(Math.exp(-(i * i) / (2 * sigma * sigma)));
  const sum = k.reduce((a, b) => a + b);
  const table = (n) => Array.from({ length: n }, (_, i) => {
    const lo = Math.max(i - r, 0), hi = Math.min(i + r + 1, n);
    const part = k.slice(lo - i + r, hi - i + r);
    const s = hi - lo === 2 * r + 1 ? sum : part.reduce((a, b) => a + b);
    return [lo, part.map((v) => v / s)];
  });
  return pass(pass(img, img.w, true, table(img.w)), img.h, false, table(img.h));
}

export function crop(img, left, top, right, bottom) {
  const out = make(right - left, bottom - top);
  for (let y = Math.max(top, 0); y < Math.min(bottom, img.h); y++) {
    out.d.set(img.d.subarray((y * img.w + left) * 3, (y * img.w + right) * 3),
      (y - top) * out.w * 3);
  }
  return out;
}

export function fromRGBA({ width, height, data }) {
  const img = make(width, height);
  for (let i = 0, j = 0; i < data.length; i += 4, j += 3) {
    const a = data[i + 3] / 255;                 // transparent areas read as white
    for (let c = 0; c < 3; c++) img.d[j + c] = data[i + c] * a + 255 * (1 - a);
  }
  return img;
}
