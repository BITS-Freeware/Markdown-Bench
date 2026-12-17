<?php
// PHP engine for the battery: league/commonmark. Same protocol:
//   ENGINE FLAVOR convert LIST OUTDIR | time LIST WARM_MS SAMPLE_MS SAMPLES [PREWARM_MS] | once FILE N
require __DIR__ . '/vendor/autoload.php';
use League\CommonMark\CommonMarkConverter;
use League\CommonMark\GithubFlavoredMarkdownConverter;
[$_, $engine, $flavor, $mode] = array_slice($argv, 0, 4);
$rest = array_slice($argv, 4);
if ($engine !== 'league-commonmark') { fwrite(STDERR, "unknown engine\n"); exit(2); }
$cfg = ['html_input' => 'allow', 'allow_unsafe_links' => true];
$conv = $flavor === 'gfm' ? new GithubFlavoredMarkdownConverter($cfg) : new CommonMarkConverter($cfg);
$render = fn(string $t): string => $conv->convert($t)->getContent();
$list = fn($p) => array_values(array_filter(explode("\n", file_get_contents($p)), 'strlen'));
$sink = 0;
if ($mode === 'convert') {
  foreach ($list($rest[0]) as $i => $p) file_put_contents("{$rest[1]}/$i.html", $render(file_get_contents($p)));
} elseif ($mode === 'time') {
  $warm = (int)$rest[1] * 1000000; $sample = (int)$rest[2] * 1000000; $samples = (int)$rest[3];
  $prewarm = (int)($rest[4] ?? 0) * 1000000;
  $paths = $list($rest[0]);
  if ($prewarm > 0) {
    $texts = array_map('file_get_contents', $paths);
    $t0 = hrtime(true);
    while (hrtime(true) - $t0 < $prewarm) {
      foreach ($texts as $t) { $sink += strlen($render($t)); if (hrtime(true) - $t0 >= $prewarm) break; }
    }
  }
  foreach ($paths as $p) {
    $text = file_get_contents($p);
    $t0 = hrtime(true); $n = 0;
    while ($n < 2 || hrtime(true) - $t0 < $warm) { $sink += strlen($render($text)); $n++; }
    $per = max(intdiv(hrtime(true) - $t0, $n), 1);
    $iters = max(intdiv($sample, $per), 1);
    $out = [];
    for ($s = 0; $s < $samples; $s++) {
      $t = hrtime(true);
      for ($i = 0; $i < $iters; $i++) $sink += strlen($render($text));
      $out[] = sprintf('%.1f', (hrtime(true) - $t) / $iters);
    }
    echo "$p\t" . strlen($text) . "\t" . implode(',', $out) . "\t$iters\t" . strlen($render($text)) . "\n";
  }
} elseif ($mode === 'once') {
  $text = file_get_contents($rest[0]);
  for ($i = 0; $i < (int)$rest[1]; $i++) $sink += strlen($render($text));
}
fwrite(STDERR, "sink $sink\n");
