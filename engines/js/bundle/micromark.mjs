import { micromark } from 'micromark'; import { gfm, gfmHtml } from 'micromark-extension-gfm'; globalThis.r = (t) => micromark(t, { extensions: [gfm()], htmlExtensions: [gfmHtml()] });
