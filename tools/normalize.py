# -*- coding: utf-8 -*-
"""HTML normalizer for comparing Markdown engines' output.

Derived from cmark's test/normalize.py (Copyright (c) 2014 John MacFarlane,
BSD 2-clause), which was derived from the markdowntest project (Copyright (c)
2013 Karl Dubost, MIT). See LICENSES/ for both notices.

Two levels:

  normalize_html(html)                  cmark's normalizer with its bugs fixed
                                        ("strict": what the spec's own test
                                        runner means to compare)
  normalize_html(html, canonical=True)  the same, plus the equivalences listed
                                        in CANONICAL_RULES: different HTML
                                        spellings of the same parse

The battery scores with the canonical level, because a conformance score
should say whether an engine read the Markdown the way the spec does, not
whether its renderer spells HTML the way cmark's does. The strict score is
kept next to it so the effect of every rule stays visible.
"""
from html.parser import HTMLParser
from urllib.parse import quote, unquote
from html.entities import name2codepoint
import sys
import re
import html
import html.entities

# Fixes to cmark's normalizer that apply at both levels.
STRICT_FIXES = [
    "Whitespace means HTML whitespace (space, tab, LF, CR, FF). Python's \\s and "
    "str.strip() also take U+00A0, so a literal no-break space was dropped while "
    "&nbsp; was kept.",
    'A literal " in text equals &quot; (cmark only equated them when both came in as references).',
    "href and src are compared after percent-decoding (cmark's check tests the "
    "attribute's value where it means its name, so it never ran).",
    "HTML5 entity names missing from the HTML 4 table (&apos;) are decoded.",
    'An attribute without a value equals the same attribute with an empty value (<a x> and <a x="">).',
]

# Spellings the canonical level treats as equal. Each one is a way two
# renderers write the same parse; none of them merges two different parses
# of the Markdown source.
CANONICAL_RULES = [
    "<s> and <strike> equal <del> (strikethrough).",
    'style="text-align: X" on th and td equals align="X" (cmark-gfm itself has an option for either).',
    "An empty <tbody></tbody> equals no tbody.",
    "A task-list checkbox is <input type=checkbox> with or without checked: the "
    "disabled, readonly, and class attributes, the task-list classes on ul, ol, and li, "
    "a <label> without attributes around the item, and the space between the checkbox "
    "and its text are presentation.",
    'A language on <pre class="X"><code> equals <pre><code class="language-X">.',
    "One newline at the very end of a code block's text is not significant.",
    '<ol type="1"> and <ol start="1"> equal <ol>.',
    'An <img> without alt equals alt="".',
    "A run of whitespace in an alt attribute equals one space: a line break inside an "
    "image description is a line ending in some renderers and a space in others (cmark), "
    "and alternative text is shown and read out with whitespace collapsed either way.",
    "A reference to an entity HTML does not define (&x;) equals its escaped text (&amp;x;), as a browser shows it.",
    "Whitespace at the very start and end of the whole output is not significant.",
]

HTML_WS = " \t\n\r\f"
whitespace_re = re.compile(r"[ \t\n\r\f]+")
text_align_re = re.compile(r"^\s*text-align\s*:\s*(left|right|center)\s*;?\s*$", re.I)
TASK_CLASSES = {"task-list", "contains-task-list", "task-list-item", "task-list-item-checkbox",
                "enabled", "task-list-item-label"}
RENAME = {"s": "del", "strike": "del"}


class MyHTMLParser(HTMLParser):
    def __init__(self, canonical=False):
        HTMLParser.__init__(self)
        self.convert_charrefs = False
        self.canonical = canonical
        self.last = "starttag"
        self.in_pre = False
        self.output = ""
        self.last_tag = ""
        self.pre_class = None      # (offset in output just after "<pre", class) while undecided
        self.after_checkbox = False
        self.labels = []           # for each open <label>: was it dropped?

    def flush_pre(self):
        """<pre class> was not followed by <code>: put its class back."""
        if self.pre_class:
            off, cls = self.pre_class
            self.output = (self.output[:off] + ' class="' + html.escape(cls, quote=True) + '"'
                           + self.output[off:])
            self.pre_class = None

    def handle_data(self, data):
        self.flush_pre()
        after_tag = self.last == "endtag" or self.last == "starttag"
        after_block_tag = after_tag and self.is_block_tag(self.last_tag)
        if after_tag and self.last_tag == "br":
            data = data.lstrip('\n')
        if not self.in_pre:
            data = whitespace_re.sub(' ', data)
        data = data.replace('"', "&quot;")
        if after_block_tag and not self.in_pre:
            if self.last == "starttag":
                data = data.lstrip(HTML_WS)
            elif self.last == "endtag":
                data = data.strip(HTML_WS)
        if self.after_checkbox:
            data = data.lstrip(HTML_WS + "\u00a0")
            self.after_checkbox = False
        self.output += data
        self.last = "data"

    def handle_endtag(self, tag):
        self.flush_pre()
        self.after_checkbox = False
        if self.canonical:
            tag = RENAME.get(tag, tag)
            if tag == "label" and self.labels and self.labels.pop():
                return
            if tag == "code" and self.in_pre and self.output.endswith("\n"):
                self.output = self.output[:-1]
            if tag == "tbody" and self.output.endswith("<tbody>"):
                self.output = self.output[:-len("<tbody>")]
                self.last_tag = tag
                self.last = "endtag"
                return
        if tag == "pre":
            self.in_pre = False
        elif self.is_block_tag(tag):
            self.output = self.output.rstrip(HTML_WS)
        self.output += "</" + tag + ">"
        self.last_tag = tag
        self.last = "endtag"

    def canonical_attrs(self, tag, attrs):
        d = dict(attrs)
        if tag in ("th", "td") and d.get("style"):
            m = text_align_re.match(d["style"])
            if m:
                attrs = [(k, v) for k, v in attrs if k != "style"] + [("align", m.group(1).lower())]
        if tag == "ol":
            attrs = [(k, v) for k, v in attrs
                     if not (k == "type" and v == "1") and not (k == "start" and v == "1")]
        if tag == "input" and (d.get("type") or "").lower() == "checkbox":
            attrs = [("type", "checkbox")] + ([("checked", "")] if "checked" in d else [])
            self.after_checkbox = True
        if tag in ("ul", "ol", "li") and d.get("class") is not None:
            if set(d["class"].split()) <= TASK_CLASSES:
                attrs = [(k, v) for k, v in attrs if k != "class"]
        if tag == "img" and "alt" not in d:
            attrs = attrs + [("alt", "")]
        if tag == "img" and d.get("alt"):
            attrs = [(k, whitespace_re.sub(" ", v) if k == "alt" else v) for k, v in attrs]
        if tag == "pre" and d.get("class") and len(d["class"].split()) == 1 and len(attrs) == 1:
            # Decided when the next thing arrives: a <code> takes the class.
            self.pre_class = (len(self.output) + len("<pre"), d["class"])
            return []
        if tag == "code" and self.pre_class and not attrs:
            attrs = [("class", "language-" + self.pre_class[1])]
            self.pre_class = None
        return attrs

    def handle_starttag(self, tag, attrs):
        self.after_checkbox = False
        if self.canonical:
            tag = RENAME.get(tag, tag)
            if not (tag == "code" and not attrs):
                self.flush_pre()
            if tag == "label":
                drop = not attrs or (len(attrs) == 1 and attrs[0][0] == "class"
                                     and set((attrs[0][1] or "").split()) <= TASK_CLASSES)
                self.labels.append(drop)
                if drop:
                    return
            attrs = self.canonical_attrs(tag, attrs)
        if tag == "pre":
            self.in_pre = True
        if self.is_block_tag(tag):
            self.output = self.output.rstrip(HTML_WS)
        self.output += "<" + tag
        # For now we don't strip out 'extra' attributes, because of
        # raw HTML test cases.
        if attrs:
            attrs.sort(key=lambda kv: (kv[0], kv[1] or ""))
            for (k, v) in attrs:
                self.output += " " + k
                if k in ['href', 'src'] and v is not None:
                    self.output += ("=" + '"' + quote(unquote(v), safe='/') + '"')
                else:
                    self.output += ("=" + '"' + html.escape(v or "", quote=True) + '"')
        self.output += ">"
        self.last_tag = tag
        self.last = "starttag"

    def handle_startendtag(self, tag, attrs):
        """Ignore closing tag for self-closing """
        self.handle_starttag(tag, attrs)
        self.last_tag = tag
        self.last = "endtag"

    def handle_comment(self, data):
        self.flush_pre()
        self.output += '<!--' + data + '-->'
        self.last = "comment"

    def handle_decl(self, data):
        self.flush_pre()
        self.output += '<!' + data + '>'
        self.last = "decl"

    def unknown_decl(self, data):
        self.flush_pre()
        self.output += '<!' + data + '>'
        self.last = "decl"

    def handle_pi(self, data):
        self.flush_pre()
        self.output += '<?' + data + '>'
        self.last = "pi"

    def handle_entityref(self, name):
        self.flush_pre()
        try:
            c = chr(name2codepoint[name])
        except KeyError:
            c = html.entities.html5.get(name + ";")
        fallback = '&' + name + ';'
        if c is None and self.canonical:
            fallback = '&amp;' + name + ';'
        self.output_char(c, fallback)
        self.last = "ref"

    def handle_charref(self, name):
        self.flush_pre()
        try:
            if name.startswith("x") or name.startswith("X"):
                c = chr(int(name[1:], 16))
            else:
                c = chr(int(name))
        except (ValueError, OverflowError):
            c = None
        self.output_char(c, '&' + name + ';')
        self.last = "ref"

    # Helpers.
    def output_char(self, c, fallback):
        if self.after_checkbox and c in (" ", "\u00a0"):
            return  # flexmark separates a checkbox from its text with &nbsp;
        self.after_checkbox = False
        if c == '<':
            self.output += "&lt;"
        elif c == '>':
            self.output += "&gt;"
        elif c == '&':
            self.output += "&amp;"
        elif c == '"':
            self.output += "&quot;"
        elif c is None:
            self.output += fallback
        else:
            self.output += c

    def is_block_tag(self, tag):
        return (tag in ['article', 'header', 'aside', 'hgroup', 'blockquote',
                        'hr', 'iframe', 'body', 'li', 'map', 'button', 'object', 'canvas',
                        'ol', 'caption', 'output', 'col', 'p', 'colgroup', 'pre', 'dd',
                        'progress', 'div', 'section', 'dl', 'table', 'td', 'dt',
                        'tbody', 'embed', 'textarea', 'fieldset', 'tfoot', 'figcaption',
                        'th', 'figure', 'thead', 'footer', 'tr', 'form', 'ul',
                        'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'video', 'script', 'style'])


html_chunk_re = re.compile(r"(\<!\[CDATA\[.*?\]\]\>|\<[^>]*\>|[^<]+)")


def normalize_html(text, canonical=False):
    r"""
    Return normalized form of HTML which ignores insignificant output
    differences:

    Multiple inner whitespaces are collapsed to a single space (except
    in pre tags):

        >>> normalize_html("<p>a  \t b</p>")
        '<p>a b</p>'

        >>> normalize_html("<p>a  \t\nb</p>")
        '<p>a b</p>'

    * Whitespace surrounding block-level tags is removed.

        >>> normalize_html("<p>a  b</p>")
        '<p>a b</p>'

        >>> normalize_html(" <p>a  b</p>")
        '<p>a b</p>'

        >>> normalize_html("<p>a  b</p> ")
        '<p>a b</p>'

        >>> normalize_html("\n\t<p>\n\t\ta  b\t\t</p>\n\t")
        '<p>a b</p>'

        >>> normalize_html("<i>a  b</i> ")
        '<i>a b</i> '

    * Self-closing tags are converted to open tags.

        >>> normalize_html("<br />")
        '<br>'

    * Attributes are sorted and lowercased.

        >>> normalize_html('<a title="bar" HREF="foo">x</a>')
        '<a href="foo" title="bar">x</a>'

    * References are converted to unicode, except that '<', '>', '&', and
      '"' are rendered using entities.

        >>> normalize_html("&forall;&amp;&gt;&lt;&quot;")
        '∀&amp;&gt;&lt;&quot;'

    * A no-break space is not whitespace, however it is written.

        >>> normalize_html("<p>  a</p>") == normalize_html("<p>&nbsp; a</p>")
        True

    The canonical level also equates spellings of one parse:

        >>> normalize_html('<p><s>a</s></p>', canonical=True)
        '<p><del>a</del></p>'

        >>> normalize_html('<td style="text-align: right;">a</td>', canonical=True)
        '<td align="right">a</td>'

        >>> normalize_html('<table><thead></thead><tbody></tbody></table>', canonical=True)
        '<table><thead></thead></table>'

        >>> normalize_html('<ul class="contains-task-list"><li class="task-list-item">'
        ...                '<input class="x" disabled="disabled" checked type="checkbox">foo</li></ul>', canonical=True)
        '<ul><li><input checked="" type="checkbox">foo</li></ul>'

        >>> normalize_html('<ul><li><input checked="" disabled="" type="checkbox"> foo</li></ul>', canonical=True)
        '<ul><li><input checked="" type="checkbox">foo</li></ul>'

        >>> normalize_html('<pre class="rust"><code>a\n</code></pre>', canonical=True)
        '<pre><code class="language-rust">a</code></pre>'

        >>> normalize_html('<pre class="rust">a\n</pre>', canonical=True)
        '<pre class="rust">a\n</pre>'

        >>> normalize_html('<pre><code>a\n\n</code></pre>', canonical=True)
        '<pre><code>a\n</code></pre>'

        >>> normalize_html('<ol type="1" start="3"><li>a</li></ol>', canonical=True)
        '<ol start="3"><li>a</li></ol>'

        >>> normalize_html('<ul class="task-list"><li><label><input type="checkbox" />foo</label></li></ul>', canonical=True)
        '<ul><li><input type="checkbox">foo</li></ul>'

        >>> normalize_html('<p><img src="/u"> &x; &amp;x;</p>', canonical=True)
        '<p><img alt="" src="/u"> &amp;x; &amp;x;</p>'

        >>> one, other = '<p><img src="/u" alt="a\nb"></p>', '<p><img src="/u" alt="a b"></p>'
        >>> normalize_html(one, canonical=True) == normalize_html(other, canonical=True)
        True

        >>> normalize_html('<p><img src="/u" alt="a\nb"></p>') == normalize_html('<p><img src="/u" alt="a b"></p>')
        False
    """
    try:
        parser = MyHTMLParser(canonical)
        # We work around HTMLParser's limitations parsing CDATA
        # by breaking the input into chunks and passing CDATA chunks
        # through verbatim.
        for chunk in re.finditer(html_chunk_re, text):
            if chunk.group(0)[:8] == "<![CDATA":
                parser.output += chunk.group(0)
            else:
                parser.feed(chunk.group(0))
        parser.close()
        parser.flush_pre()
        return parser.output.strip(HTML_WS) if canonical else parser.output
    except Exception as e:  # a normalizer failure must not take a run down
        sys.stderr.write("Normalization error: " + repr(e) + "\n")
        return text  # on error, return unnormalized HTML


if __name__ == "__main__":
    import doctest
    print(doctest.testmod())
