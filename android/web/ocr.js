// PP-OCR text recognition running on the phone with ONNX Runtime (WebAssembly).
import * as ort from './vendor/ort.wasm.min.mjs';

const MIN_WIDTH = 160;
let ready = null;

export function load() {
  ready ??= (async () => {
    ort.env.wasm.numThreads = 1;
    ort.env.wasm.wasmPaths = new URL('./vendor/', import.meta.url).href;
    const [model, chars] = await Promise.all([
      fetch('./vendor/rec.onnx').then((r) => r.arrayBuffer()),
      fetch('./vendor/chars.json').then((r) => r.json()),
    ]);
    const session = await ort.InferenceSession.create(model, { executionProviders: ['wasm'] });
    return { session, chars: ['', ...chars, ' '] };
  })();
  ready.catch(() => { ready = null; });
  return ready;
}

// img: {w, h: 48, d}. Returns [text, confidence].
export async function recognize(img) {
  const { session, chars } = await load();
  const width = Math.max(MIN_WIDTH, img.w), input = new Float32Array(3 * 48 * width);
  for (let y = 0; y < 48; y++) {
    for (let x = 0; x < img.w; x++) {
      for (let c = 0; c < 3; c++) input[c * 48 * width + y * width + x] = img.d[(y * img.w + x) * 3 + c] / 127.5 - 1;
    }
  }
  const out = await session.run({ [session.inputNames[0]]: new ort.Tensor('float32', input, [1, 3, 48, width]) });
  const { data, dims } = out[session.outputNames[0]];
  const [, steps, classes] = dims;
  let text = '', total = 0, count = 0, previous = -1;
  for (let t = 0; t < steps; t++) {
    let best = 0;
    for (let i = 1; i < classes; i++) if (data[t * classes + i] > data[t * classes + best]) best = i;
    if (best && best !== previous) { text += chars[best]; total += data[t * classes + best]; count++; }
    previous = best;
  }
  return [text.trim(), count ? total / count : 0];
}
