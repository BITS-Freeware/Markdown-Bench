import { Parser, HtmlRenderer } from 'commonmark'; const p = new Parser(), w = new HtmlRenderer(); globalThis.r = (t) => w.render(p.parse(t));
