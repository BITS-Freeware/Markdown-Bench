# Ruby engines for the battery: kramdown, redcarpet. Same protocol:
#   ENGINE FLAVOR convert LIST OUTDIR | time LIST WARM_MS SAMPLE_MS SAMPLES [PREWARM_MS] | once FILE N
engine, flavor, mode, *rest = ARGV
gfm = flavor == 'gfm'
render = case engine
when 'kramdown'
  require 'kramdown'
  # kramdown is its own dialect. Heading ids and typographic replacement are
  # turned off, since neither CommonMark nor GFM has them.
  plain = { auto_ids: false, smart_quotes: %w[apos apos quot quot], entity_output: :as_input,
            typographic_symbols: { hellip: '...', mdash: '---', ndash: '--', laquo: '<<', raquo: '>>',
                                   laquo_space: '<< ', raquo_space: ' >>' } }
  if gfm
    require 'kramdown-parser-gfm'
    opts = plain.merge(input: 'GFM', hard_wrap: false)
    ->(t) { Kramdown::Document.new(t, opts).to_html }
  else
    ->(t) { Kramdown::Document.new(t, plain).to_html }
  end
when 'redcarpet'
  require 'redcarpet'
  # Redcarpet follows markdown.pl; these options bring it closest to CommonMark.
  opts = { fenced_code_blocks: true, no_intra_emphasis: true, lax_spacing: true, space_after_headers: true }
  opts = opts.merge(tables: true, autolink: true, strikethrough: true) if gfm
  md = Redcarpet::Markdown.new(Redcarpet::Render::HTML.new, opts)
  ->(t) { md.render(t) }
else abort "unknown engine #{engine}"
end
read = ->(p) { File.binread(p).force_encoding('UTF-8').scrub }
list = ->(p) { File.read(p).split("\n").reject(&:empty?) }
now = -> { Process.clock_gettime(Process::CLOCK_MONOTONIC, :nanosecond) }
sink = 0
case mode
when 'convert'
  list.(rest[0]).each_with_index { |p, i| File.write("#{rest[1]}/#{i}.html", render.(read.(p))) }
when 'time'
  warm = rest[1].to_i * 1_000_000; sample = rest[2].to_i * 1_000_000; samples = rest[3].to_i
  prewarm = rest[4].to_i * 1_000_000
  paths = list.(rest[0])
  if prewarm > 0
    texts = paths.map { |p| read.(p) }
    t0 = now.()
    catch(:warm) do
      loop { texts.each { |t| sink += render.(t).bytesize; throw :warm if now.() - t0 >= prewarm } }
    end
  end
  paths.each do |p|
    text = read.(p)
    t0 = now.(); n = 0
    while n < 2 || now.() - t0 < warm
      sink += render.(text).bytesize; n += 1
    end
    per = [(now.() - t0) / n, 1].max
    iters = [sample / per, 1].max
    out = (1..samples).map do
      t = now.()
      iters.times { sink += render.(text).bytesize }
      format('%.1f', (now.() - t).to_f / iters)
    end
    puts "#{p}\t#{text.bytesize}\t#{out.join(',')}\t#{iters}\t#{render.(text).bytesize}"; $stdout.flush
  end
when 'once'
  text = read.(rest[0]); rest[1].to_i.times { sink += render.(text).bytesize }
else abort "unknown mode"
end
$stderr.puts "sink #{sink}"
