/* C engines for the battery: cmark, cmark-gfm, md4c. One binary per engine
   (cmark and cmark-gfm export the same symbols). Same protocol:
     ENGINE FLAVOR convert LIST OUTDIR | time LIST WARM SAMPLE N [PREWARM] | once FILE N
   render() returns a fresh malloc'd buffer and a cheap value for the sink; the
   output's length is only measured outside the timed loops (cmark returns a
   C string without its length, and a strlen per render would be a cost the
   other engines do not pay). */
#define _POSIX_C_SOURCE 200809L
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
static int gfm;
#if defined(ENGINE_CMARK)
#include "cmark.h"
static size_t render(const char *s, size_t n, char **out) {
  *out = cmark_markdown_to_html(s, n, CMARK_OPT_UNSAFE);
  return (unsigned char)(*out)[0];
}
static size_t outlen(const char *out, size_t r) { (void)r; return strlen(out); }
static void setup(void) { if (gfm) { fprintf(stderr, "unsupported\n"); exit(3); } }
#elif defined(ENGINE_CMARK_GFM)
#include "cmark-gfm.h"
#include "cmark-gfm-core-extensions.h"
static cmark_llist *exts;
static size_t render(const char *s, size_t n, char **out) {
  cmark_parser *p = cmark_parser_new(CMARK_OPT_UNSAFE);
  if (gfm) {
    const char *names[] = {"table", "strikethrough", "autolink", "tagfilter", "tasklist"};
    for (int i = 0; i < 5; i++)
      cmark_parser_attach_syntax_extension(p, cmark_find_syntax_extension(names[i]));
  }
  cmark_parser_feed(p, s, n);
  cmark_node *doc = cmark_parser_finish(p);
  *out = cmark_render_html(doc, CMARK_OPT_UNSAFE, gfm ? cmark_parser_get_syntax_extensions(p) : NULL);
  cmark_node_free(doc);
  cmark_parser_free(p);
  return (unsigned char)(*out)[0];
}
static size_t outlen(const char *out, size_t r) { (void)r; return strlen(out); }
static void setup(void) { cmark_gfm_core_extensions_ensure_registered(); (void)exts; }
#elif defined(ENGINE_MD4C)
#include "md4c-html.h"
typedef struct { char *buf; size_t len, cap; } sb;
static void cb(const MD_CHAR *t, MD_SIZE n, void *u) {
  sb *b = u;
  if (b->len + n + 1 > b->cap) { b->cap = (b->len + n + 1) * 2; b->buf = realloc(b->buf, b->cap); }
  memcpy(b->buf + b->len, t, n); b->len += n; b->buf[b->len] = 0;
}
static size_t render(const char *s, size_t n, char **out) {
  sb b = {malloc(n + n / 2 + 64), 0, n + n / 2 + 64};
  b.buf[0] = 0;
  unsigned flags = gfm ? MD_DIALECT_GITHUB : MD_DIALECT_COMMONMARK;
  md_html(s, (MD_SIZE)n, cb, &b, flags, 0);
  *out = b.buf;
  return b.len;
}
static size_t outlen(const char *out, size_t r) { (void)out; return r; }
static void setup(void) {}
#endif

static char *slurp(const char *path, size_t *n) {
  FILE *f = fopen(path, "rb"); if (!f) { perror(path); exit(2); }
  fseek(f, 0, SEEK_END); long len = ftell(f); fseek(f, 0, SEEK_SET);
  char *b = malloc(len + 1); *n = fread(b, 1, len, f); b[*n] = 0; fclose(f); return b;
}
static long long now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1000000000LL + t.tv_nsec; }

int main(int argc, char **argv) {
  gfm = strcmp(argv[2], "gfm") == 0;
  setup();
  size_t sink = 0, n; char *out;
  if (!strcmp(argv[3], "once")) {
    char *s = slurp(argv[4], &n); int k = atoi(argv[5]);
    for (int i = 0; i < k; i++) { sink += render(s, n, &out); free(out); }
  } else {
    size_t ln; char *l = slurp(argv[4], &ln); int idx = 0;
    long long prewarm = (!strcmp(argv[3], "time") && argc > 8) ? atoll(argv[8]) * 1000000LL : 0;
    if (prewarm > 0) {
      char *l2 = strdup(l); int cnt = 0, cap = 16; char **texts = malloc(cap * sizeof *texts); size_t *lens = malloc(cap * sizeof *lens);
      for (char *p = strtok(l2, "\n"); p; p = strtok(NULL, "\n")) {
        if (cnt == cap) { cap *= 2; texts = realloc(texts, cap * sizeof *texts); lens = realloc(lens, cap * sizeof *lens); }
        texts[cnt] = slurp(p, &lens[cnt]); cnt++;
      }
      long long t0 = now(); int done = 0;
      while (!done && cnt > 0)
        for (int i = 0; i < cnt; i++) {
          sink += render(texts[i], lens[i], &out); free(out);
          if (now() - t0 >= prewarm) { done = 1; break; }
        }
      for (int i = 0; i < cnt; i++) free(texts[i]);
      free(texts); free(lens); free(l2);
    }
    for (char *p = strtok(l, "\n"); p; p = strtok(NULL, "\n"), idx++) {
      char *s = slurp(p, &n);
      if (!strcmp(argv[3], "convert")) {
        char path[4096]; snprintf(path, sizeof path, "%s/%d.html", argv[5], idx);
        size_t m = render(s, n, &out); m = outlen(out, m); FILE *f = fopen(path, "wb"); fwrite(out, 1, m, f); fclose(f); free(out);
      } else {
        long long warm = atoll(argv[5]) * 1000000LL, sample = atoll(argv[6]) * 1000000LL; int samples = atoi(argv[7]);
        long long t0 = now(), k = 0;
        while (k < 2 || now() - t0 < warm) { sink += render(s, n, &out); free(out); k++; }
        long long per = (now() - t0) / k; if (per < 1) per = 1;
        long long iters = sample / per; if (iters < 1) iters = 1;
        printf("%s\t%zu\t", p, n);
        for (int j = 0; j < samples; j++) {
          long long t = now();
          for (long long i = 0; i < iters; i++) { sink += render(s, n, &out); free(out); }
          printf("%s%.1f", j ? "," : "", (double)(now() - t) / iters);
        }
        size_t m = render(s, n, &out); m = outlen(out, m); free(out);
        printf("\t%lld\t%zu\n", iters, m); fflush(stdout);
      }
      free(s);
    }
  }
  fprintf(stderr, "sink %zu\n", sink);
  return 0;
}
