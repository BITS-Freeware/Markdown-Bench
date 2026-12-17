// JavaScript engines for the battery. Same protocol as every harness:
//   node harness.mjs ENGINE FLAVOR convert LIST OUTDIR
//   node harness.mjs ENGINE FLAVOR time LIST WARM_MS SAMPLE_MS SAMPLES [PREWARM_MS]
//   node harness.mjs ENGINE FLAVOR once FILE N
import fs from 'node:fs';
import { createRequire } from 'node:module';

const [engine, flavor, mode, ...rest] = process.argv.slice(2);
const gfm = flavor === 'gfm';
if (!gfm && flavor !== 'commonmark') throw new Error(`unknown flavor ${flavor}`);

async function make(name) {
  switch (name) {
    case 'marked': {
      const { Marked } = await import('marked');
      const m = new Marked({ gfm, async: false });
      return (t) => m.parse(t);
    }
    case 'markdown-it': {
      const { default: MarkdownIt } = await import('markdown-it');
      const md = gfm
        ? new MarkdownIt('default', { html: true, linkify: true })
        : new MarkdownIt('commonmark');
      // linkify stays on its defaults: fuzzyLink would also link bare www.
      // addresses (6 more GFM examples) but links every bare domain too,
      // and agrees with cmark-gfm on 51 fewer of the 800 READMEs.
      // Every URL scheme passes, as in the other harnesses (markdown-it's
      // default drops javascript:, vbscript:, file: and most data: links).
      md.validateLink = () => true;
      return (t) => md.render(t);
    }
    case 'micromark': {
      const { micromark } = await import('micromark');
      const opts = { allowDangerousHtml: true, allowDangerousProtocol: true };
      if (gfm) {
        const { gfm: ext, gfmHtml } = await import('micromark-extension-gfm');
        opts.extensions = [ext()];
        opts.htmlExtensions = [gfmHtml()];
      }
      return (t) => micromark(t, opts);
    }
    case 'commonmark.js': {
      if (gfm) throw new Error('unsupported');
      const require = createRequire(import.meta.url);
      const cm = require('commonmark');
      const reader = new cm.Parser();
      const writer = new cm.HtmlRenderer();
      return (t) => writer.render(reader.parse(t));
    }
    case 'zmark-wasm': {
      const z = await import(new URL('../zmark-src/current/crates/zmark-wasm/pkg/zmark.js', import.meta.url));
      z.initSync({ module: fs.readFileSync(new URL('../zmark-src/current/crates/zmark-wasm/pkg/zmark_bg.wasm', import.meta.url)) });
      const opts = new z.Options();
      if (gfm) opts.enableBuiltin('gfm');
      return (t) => z.renderHtmlWith(t, opts);
    }
    case 'zmark-wasm-baseline': {
      // The wasm build checked in at the second checkout.
      const z = await import(new URL('../zmark-src/baseline/crates/zmark-wasm/pkg/zmark.js', import.meta.url));
      z.initSync({ module: fs.readFileSync(new URL('../zmark-src/baseline/crates/zmark-wasm/pkg/zmark_bg.wasm', import.meta.url)) });
      const opts = new z.Options();
      if (gfm) opts.enableBuiltin('gfm');
      return (t) => z.renderHtmlWith(t, opts);
    }
    case 'zmark-wasm-html': {
      // zMark's smaller module, which renders HTML only.
      const z = await import(new URL('../zmark-src/current/crates/zmark-wasm/pkg/html/zmark.js', import.meta.url));
      z.initSync({ module: fs.readFileSync(new URL('../zmark-src/current/crates/zmark-wasm/pkg/html/zmark_bg.wasm', import.meta.url)) });
      const opts = new z.Options();
      if (gfm) opts.enableBuiltin('gfm');
      return (t) => z.renderHtmlWith(t, opts);
    }
    default:
      throw new Error(`unknown engine ${name}`);
  }
}

let render;
try {
  render = await make(engine);
} catch (e) {
  if (e.message === 'unsupported') { console.error('unsupported'); process.exit(3); }
  throw e;
}
const read = (p) => fs.readFileSync(p, 'utf8');
const list = (p) => read(p).split('\n').filter(Boolean);
let sink = 0;
const now = () => process.hrtime.bigint();

if (mode === 'convert') {
  list(rest[0]).forEach((p, i) => fs.writeFileSync(`${rest[1]}/${i}.html`, render(read(p))));
} else if (mode === 'time') {
  const warm = BigInt(rest[1]) * 1000000n, sample = BigInt(rest[2]) * 1000000n;
  const samples = Number(rest[3]);
  const prewarm = BigInt(rest[4] || 0) * 1000000n;
  const paths = list(rest[0]);
  if (prewarm > 0n) {
    const texts = paths.map(read);
    const t0 = now();
    warm: for (;;) {
      for (const text of texts) {
        sink += render(text).length;
        if (now() - t0 >= prewarm) break warm;
      }
    }
  }
  for (const p of paths) {
    const text = read(p);
    const t0 = now();
    let n = 0n;
    while (n < 2n || now() - t0 < warm) { sink += render(text).length; n++; }
    const per = (now() - t0) / n || 1n;
    let iters = sample / per; if (iters < 1n) iters = 1n;
    const out = [];
    for (let s = 0; s < samples; s++) {
      const t = now();
      for (let i = 0n; i < iters; i++) sink += render(text).length;
      out.push((Number(now() - t) / Number(iters)).toFixed(1));
    }
    console.log(`${p}\t${Buffer.byteLength(text)}\t${out.join(',')}\t${iters}\t${Buffer.byteLength(render(text))}`);
  }
} else if (mode === 'once') {
  const text = read(rest[0]);
  for (let i = 0; i < Number(rest[1]); i++) sink += render(text).length;
} else throw new Error(`unknown mode ${mode}`);
console.error(`sink ${sink}`);
