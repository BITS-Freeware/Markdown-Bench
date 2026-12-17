// .NET engine for the battery: Markdig. Same protocol:
//   ENGINE FLAVOR convert LIST OUTDIR | time LIST WARM_MS SAMPLE_MS SAMPLES [PREWARM_MS] | once FILE N
using System.Diagnostics;
using System.Text;
using Markdig;

var a = args;
if (a[0] != "markdig") throw new ArgumentException("unknown engine");
bool gfm = a[1] == "gfm";
var b = new MarkdownPipelineBuilder();
// UseGfmRules: Markdig's GFM table rules (its default pipe tables are more permissive).
if (gfm) b = b.UsePipeTables(new Markdig.Extensions.Tables.PipeTableOptions { UseGfmRules = true }).UseEmphasisExtras(Markdig.Extensions.EmphasisExtras.EmphasisExtraOptions.Strikethrough).UseAutoLinks().UseTaskLists();
var pipeline = b.Build();
Func<string, string> render = t => Markdown.ToHtml(t, pipeline);
string Read(string p) => Encoding.UTF8.GetString(File.ReadAllBytes(p));
string[] List(string p) => Read(p).Split('\n', StringSplitOptions.RemoveEmptyEntries);
long sink = 0;
long Now() => Stopwatch.GetTimestamp();
double Ns(long ticks) => ticks * 1e9 / Stopwatch.Frequency;
switch (a[2]) {
  case "convert": {
    var l = List(a[3]);
    for (int i = 0; i < l.Length; i++) File.WriteAllText($"{a[4]}/{i}.html", render(Read(l[i])));
    break;
  }
  case "time": {
    double warm = long.Parse(a[4]) * 1e6, sample = long.Parse(a[5]) * 1e6; int samples = int.Parse(a[6]);
    double prewarm = a.Length > 7 ? long.Parse(a[7]) * 1e6 : 0;
    var paths = List(a[3]);
    if (prewarm > 0) {
      var texts = paths.Select(Read).ToArray();
      long w0 = Now(); bool done = false;
      while (!done) foreach (var t in texts) { sink += render(t).Length; if (Ns(Now() - w0) >= prewarm) { done = true; break; } }
    }
    foreach (var p in paths) {
      var text = Read(p);
      long t0 = Now(); long n = 0;
      while (n < 2 || Ns(Now() - t0) < warm) { sink += render(text).Length; n++; }
      double per = Math.Max(Ns(Now() - t0) / n, 1);
      long iters = Math.Max((long)(sample / per), 1);
      var outs = new List<string>();
      for (int s = 0; s < samples; s++) {
        long t = Now();
        for (long i = 0; i < iters; i++) sink += render(text).Length;
        outs.Add((Ns(Now() - t) / iters).ToString("F1", System.Globalization.CultureInfo.InvariantCulture));
      }
      Console.WriteLine($"{p}\t{Encoding.UTF8.GetByteCount(text)}\t{string.Join(",", outs)}\t{iters}\t{Encoding.UTF8.GetByteCount(render(text))}");
    }
    break;
  }
  case "once": {
    var text = Read(a[3]); int n = int.Parse(a[4]);
    for (int i = 0; i < n; i++) sink += render(text).Length;
    break;
  }
}
Console.Error.WriteLine($"sink {sink}");
