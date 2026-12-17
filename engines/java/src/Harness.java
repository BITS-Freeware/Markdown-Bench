// Java engines for the battery: commonmark-java, flexmark-java. Same protocol:
//   ENGINE FLAVOR convert LIST OUTDIR | time LIST WARM_MS SAMPLE_MS SAMPLES [PREWARM_MS] | once FILE N
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.function.Function;

public class Harness {
  static Function<String, String> make(String engine, boolean gfm) {
    switch (engine) {
      case "commonmark-java": {
        List<org.commonmark.Extension> ext = gfm ? List.of(
            org.commonmark.ext.gfm.tables.TablesExtension.create(),
            org.commonmark.ext.gfm.strikethrough.StrikethroughExtension.create(),
            org.commonmark.ext.autolink.AutolinkExtension.create(),
            org.commonmark.ext.task.list.items.TaskListItemsExtension.create()) : List.of();
        var parser = org.commonmark.parser.Parser.builder().extensions(ext).build();
        var renderer = org.commonmark.renderer.html.HtmlRenderer.builder().extensions(ext).build();
        return t -> renderer.render(parser.parse(t));
      }
      case "flexmark-java": {
        var opts = new com.vladsch.flexmark.util.data.MutableDataSet();
        if (gfm) {
          // GITHUB is flexmark's CommonMark-based GitHub profile (GITHUB_DOC
          // belongs to its Markdown.pl family and agrees with cmark-gfm on far
          // fewer real documents), and the four table options are the ones
          // flexmark documents for GFM tables.
          opts.setFrom(com.vladsch.flexmark.parser.ParserEmulationProfile.GITHUB);
          opts.set(com.vladsch.flexmark.ext.tables.TablesExtension.COLUMN_SPANS, false)
              .set(com.vladsch.flexmark.ext.tables.TablesExtension.APPEND_MISSING_COLUMNS, true)
              .set(com.vladsch.flexmark.ext.tables.TablesExtension.DISCARD_EXTRA_COLUMNS, true)
              .set(com.vladsch.flexmark.ext.tables.TablesExtension.HEADER_SEPARATOR_COLUMN_MATCH, true);
          opts.set(com.vladsch.flexmark.parser.Parser.EXTENSIONS, List.of(
              com.vladsch.flexmark.ext.tables.TablesExtension.create(),
              com.vladsch.flexmark.ext.gfm.strikethrough.StrikethroughExtension.create(),
              com.vladsch.flexmark.ext.autolink.AutolinkExtension.create(),
              com.vladsch.flexmark.ext.gfm.tasklist.TaskListExtension.create()));
        } else {
          opts.setFrom(com.vladsch.flexmark.parser.ParserEmulationProfile.COMMONMARK);
        }
        // Every URL scheme passes, as in the other harnesses (flexmark's
        // default drops javascript: links).
        opts.set(com.vladsch.flexmark.html.HtmlRenderer.SUPPRESSED_LINKS, "");
        var parser = com.vladsch.flexmark.parser.Parser.builder(opts).build();
        var renderer = com.vladsch.flexmark.html.HtmlRenderer.builder(opts).build();
        return t -> renderer.render(parser.parse(t));
      }
      default: throw new IllegalArgumentException("unknown engine " + engine);
    }
  }
  static String read(String p) throws Exception { return new String(Files.readAllBytes(Path.of(p)), StandardCharsets.UTF_8); }
  static List<String> list(String p) throws Exception { return Arrays.stream(read(p).split("\n")).filter(s -> !s.isEmpty()).toList(); }

  public static void main(String[] a) throws Exception {
    var render = make(a[0], a[1].equals("gfm"));
    long sink = 0;
    switch (a[2]) {
      case "convert": {
        var l = list(a[3]);
        for (int i = 0; i < l.size(); i++) Files.writeString(Path.of(a[4] + "/" + i + ".html"), render.apply(read(l.get(i))));
        break;
      }
      case "time": {
        long warm = Long.parseLong(a[4]) * 1_000_000L, sample = Long.parseLong(a[5]) * 1_000_000L;
        int samples = Integer.parseInt(a[6]);
        long prewarm = a.length > 7 ? Long.parseLong(a[7]) * 1_000_000L : 0;
        var paths = list(a[3]);
        if (prewarm > 0) {
          var texts = new ArrayList<String>();
          for (String p : paths) texts.add(read(p));
          long t0 = System.nanoTime();
          warm:
          for (;;) for (String t : texts) { sink += render.apply(t).length(); if (System.nanoTime() - t0 >= prewarm) break warm; }
        }
        for (String p : paths) {
          String text = read(p);
          long t0 = System.nanoTime(), n = 0;
          while (n < 2 || System.nanoTime() - t0 < warm) { sink += render.apply(text).length(); n++; }
          long per = Math.max((System.nanoTime() - t0) / n, 1);
          long iters = Math.max(sample / per, 1);
          var out = new ArrayList<String>();
          for (int s = 0; s < samples; s++) {
            long t = System.nanoTime();
            for (long i = 0; i < iters; i++) sink += render.apply(text).length();
            out.add(String.format("%.1f", (double) (System.nanoTime() - t) / iters));
          }
          System.out.println(p + "\t" + text.getBytes(StandardCharsets.UTF_8).length + "\t" + String.join(",", out) + "\t" + iters
              + "\t" + render.apply(text).getBytes(StandardCharsets.UTF_8).length);
          System.out.flush();
        }
        break;
      }
      case "once": {
        String text = read(a[3]);
        int n = Integer.parseInt(a[4]);
        for (int i = 0; i < n; i++) sink += render.apply(text).length();
        break;
      }
      default: throw new IllegalArgumentException("unknown mode");
    }
    System.err.println("sink " + sink);
  }
}
