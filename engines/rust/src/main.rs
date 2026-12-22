//! Rust engines for the battery: zmark, pulldown-cmark, comrak, markdown-rs.
//! Protocol (shared by every harness):
//!   ENGINE FLAVOR convert LIST OUTDIR
//!   ENGINE FLAVOR time LIST WARM_MS SAMPLE_MS SAMPLES [PREWARM_MS]
//!   ENGINE FLAVOR once FILE N
//! `time` first renders the whole list in turn for PREWARM_MS (so a runtime
//! that compiles as it runs is warm before the first document is timed),
//! then prints one line per document:
//!   PATH <tab> INPUT_BYTES <tab> NS_PER_RENDER,... <tab> ITERATIONS <tab> OUTPUT_LENGTH
//! Every render returns a fresh output owned by the caller.
use std::hint::black_box;
use std::time::Instant;

type Render = Box<dyn FnMut(&str) -> String>;

fn engine(name: &str, gfm: bool) -> Render {
    match name {
        // zmark-baseline is the same code built against a second zMark checkout
        // (engines/rust-baseline), to measure a change before and after.
        "zmark" | "zmark-baseline" => {
            let mut options = zmark_core::extension::Options::new();
            if gfm {
                for ext in zmark_ext::by_name("gfm").unwrap() {
                    options.extension(ext);
                }
            }
            // zmark_core::to_html is zMark's documented call for one document
            // to HTML. A second checkout from before it is built without the
            // `to-html` feature and renders with the two calls it replaced.
            #[cfg(feature = "to-html")]
            let render: Render = Box::new(move |text| zmark_core::to_html(text, &options).unwrap());
            #[cfg(not(feature = "to-html"))]
            let render: Render = Box::new(move |text| {
                let doc = zmark_core::parser::try_parse_with(text, &options).unwrap();
                zmark_core::basic_html::render_with(&doc, &options)
            });
            render
        }
        #[cfg(feature = "session")]
        "zmark-session" => {
            // zMark's API for rendering many documents: one Session keeps its
            // buffers between calls. The copy out matches the fresh String
            // every other engine returns.
            let mut options = zmark_core::extension::Options::new();
            if gfm {
                for ext in zmark_ext::by_name("gfm").unwrap() {
                    options.extension(ext);
                }
            }
            let mut session = zmark_core::Session::new();
            Box::new(move |text| session.to_html(text, &options).unwrap().to_owned())
        }
        "pulldown-cmark" | "pulldown-cmark-simd" => {
            use pulldown_cmark::{Options, Parser};
            let mut opts = Options::empty();
            if gfm {
                opts = Options::ENABLE_TABLES
                    | Options::ENABLE_STRIKETHROUGH
                    | Options::ENABLE_TASKLISTS
                    | Options::ENABLE_GFM;
            }
            Box::new(move |text| {
                let mut out = String::with_capacity(text.len() * 3 / 2);
                pulldown_cmark::html::push_html(&mut out, Parser::new_ext(text, opts));
                out
            })
        }
        "comrak" => {
            let mut opts = comrak::Options::default();
            opts.render.r#unsafe = true;
            if gfm {
                opts.extension.table = true;
                opts.extension.strikethrough = true;
                opts.extension.autolink = true;
                opts.extension.tasklist = true;
                opts.render.gfm_quirks = true; // comrak 1.x has no tagfilter
            }
            Box::new(move |text| comrak::markdown_to_html(text, &opts))
        }
        "markdown-rs" => {
            let mut opts = if gfm { markdown::Options::gfm() } else { markdown::Options::default() };
            opts.compile.allow_dangerous_html = true;
            opts.compile.allow_dangerous_protocol = true;
            Box::new(move |text| markdown::to_html_with_options(text, &opts).unwrap())
        }
        other => panic!("unknown engine {other}"),
    }
}

fn read(path: &str) -> String {
    let bytes = std::fs::read(path).expect("read input");
    String::from_utf8_lossy(&bytes).into_owned()
}

fn list(path: &str) -> Vec<String> {
    std::fs::read_to_string(path)
        .expect("read list")
        .lines()
        .filter(|l| !l.is_empty())
        .map(str::to_owned)
        .collect()
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let gfm = match args[2].as_str() {
        "commonmark" => false,
        "gfm" => true,
        f => panic!("unknown flavor {f}"),
    };
    let mut render = engine(&args[1], gfm);
    let mut sink = 0usize;
    match args[3].as_str() {
        "convert" => {
            for (i, path) in list(&args[4]).iter().enumerate() {
                let out = render(&read(path));
                std::fs::write(format!("{}/{i}.html", args[5]), out).unwrap();
            }
        }
        "time" => {
            let warm_ns = args[5].parse::<u128>().unwrap() * 1_000_000;
            let sample_ns = args[6].parse::<u128>().unwrap() * 1_000_000;
            let samples: usize = args[7].parse().unwrap();
            let prewarm_ns = args.get(8).map_or(0, |a| a.parse::<u128>().unwrap()) * 1_000_000;
            let paths = list(&args[4]);
            if prewarm_ns > 0 {
                let texts: Vec<String> = paths.iter().map(|p| read(p)).collect();
                let t0 = Instant::now();
                'prewarm: loop {
                    for text in &texts {
                        sink += black_box(render(black_box(text))).len();
                        if t0.elapsed().as_nanos() >= prewarm_ns {
                            break 'prewarm;
                        }
                    }
                }
            }
            for path in paths {
                let text = read(&path);
                let t0 = Instant::now();
                let mut n: u128 = 0;
                while n < 2 || t0.elapsed().as_nanos() < warm_ns {
                    sink += black_box(render(black_box(&text))).len();
                    n += 1;
                }
                let per = (t0.elapsed().as_nanos() / n).max(1);
                let iters = (sample_ns / per).max(1);
                let mut out = Vec::new();
                for _ in 0..samples {
                    let t = Instant::now();
                    for _ in 0..iters {
                        sink += black_box(render(black_box(&text))).len();
                    }
                    out.push(format!("{:.1}", t.elapsed().as_nanos() as f64 / iters as f64));
                }
                let out_len = render(&text).len();
                println!("{path}\t{}\t{}\t{iters}\t{out_len}", text.len(), out.join(","));
            }
        }
        "once" => {
            let text = read(&args[4]);
            let n: usize = args[5].parse().unwrap();
            for _ in 0..n {
                sink += black_box(render(black_box(&text))).len();
            }
        }
        m => panic!("unknown mode {m}"),
    }
    eprintln!("sink {sink}");
}
