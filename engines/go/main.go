// Go engine for the battery (goldmark). Same protocol as every harness:
//
//	ENGINE FLAVOR convert LIST OUTDIR
//	ENGINE FLAVOR time LIST WARM_MS SAMPLE_MS SAMPLES [PREWARM_MS]
//	ENGINE FLAVOR once FILE N
//
// Every render writes into a fresh buffer, as every other harness returns a
// fresh output.
package main

import (
	"bytes"
	"fmt"
	"os"
	"strconv"
	"strings"
	"time"

	"github.com/yuin/goldmark"
	"github.com/yuin/goldmark/extension"
	"github.com/yuin/goldmark/renderer/html"
)

func list(p string) []string {
	b, err := os.ReadFile(p)
	if err != nil {
		panic(err)
	}
	var out []string
	for _, l := range strings.Split(string(b), "\n") {
		if l != "" {
			out = append(out, l)
		}
	}
	return out
}

func main() {
	a := os.Args[1:]
	if a[0] != "goldmark" {
		panic("unknown engine " + a[0])
	}
	opts := []goldmark.Option{goldmark.WithRendererOptions(html.WithUnsafe())}
	if a[1] == "gfm" {
		opts = append(opts, goldmark.WithExtensions(extension.GFM))
	} else if a[1] != "commonmark" {
		panic("unknown flavor")
	}
	md := goldmark.New(opts...)
	var last []byte
	render := func(src []byte) int {
		var buf bytes.Buffer
		if err := md.Convert(src, &buf); err != nil {
			panic(err)
		}
		last = buf.Bytes()
		return buf.Len()
	}
	sink := 0
	switch a[2] {
	case "convert":
		for i, p := range list(a[3]) {
			src, _ := os.ReadFile(p)
			render(src)
			os.WriteFile(fmt.Sprintf("%s/%d.html", a[4], i), last, 0o644)
		}
	case "time":
		warm, _ := strconv.ParseInt(a[4], 10, 64)
		sample, _ := strconv.ParseInt(a[5], 10, 64)
		samples, _ := strconv.Atoi(a[6])
		prewarm := int64(0)
		if len(a) > 7 {
			prewarm, _ = strconv.ParseInt(a[7], 10, 64)
		}
		paths := list(a[3])
		if prewarm > 0 {
			var texts [][]byte
			for _, p := range paths {
				src, _ := os.ReadFile(p)
				texts = append(texts, src)
			}
			t0 := time.Now()
		warm:
			for {
				for _, src := range texts {
					sink += render(src)
					if time.Since(t0).Nanoseconds() >= prewarm*1e6 {
						break warm
					}
				}
			}
		}
		for _, p := range paths {
			src, _ := os.ReadFile(p)
			t0 := time.Now()
			n := int64(0)
			for n < 2 || time.Since(t0).Nanoseconds() < warm*1e6 {
				sink += render(src)
				n++
			}
			per := time.Since(t0).Nanoseconds() / n
			if per < 1 {
				per = 1
			}
			iters := sample * 1e6 / per
			if iters < 1 {
				iters = 1
			}
			var out []string
			for s := 0; s < samples; s++ {
				t := time.Now()
				for i := int64(0); i < iters; i++ {
					sink += render(src)
				}
				out = append(out, fmt.Sprintf("%.1f", float64(time.Since(t).Nanoseconds())/float64(iters)))
			}
			fmt.Printf("%s\t%d\t%s\t%d\t%d\n", p, len(src), strings.Join(out, ","), iters, render(src))
		}
	case "once":
		src, _ := os.ReadFile(a[3])
		n, _ := strconv.Atoi(a[4])
		for i := 0; i < n; i++ {
			sink += render(src)
		}
	default:
		panic("unknown mode")
	}
	fmt.Fprintf(os.Stderr, "sink %d\n", sink)
}
