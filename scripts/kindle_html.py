#!/usr/bin/env python3
"""Shape an HTML reading into a Kindle page.

The wording is rephrased. Every concept from the original stays. A heading
marks each teaching, the explanation stays in a card, and a list is used
where the source already lists steps.

  python scripts/kindle_html.py reading.html
  python scripts/kindle_html.py reading.html --lang en -o reading.html

Set GEMINI_API_KEY in a .env file next to this repository.
"""

from __future__ import annotations

import argparse
import html
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

from beautify_reading import (
    BeautifyError,
    _gemini,
    api_key_from_env,
    language_of,
    resolve_output_lang,
)

ROOT = Path(__file__).resolve().parent.parent
MAX_CHARS = 400_000
ALLOWED = {
    "h1",
    "h2",
    "h3",
    "p",
    "ul",
    "ol",
    "li",
    "strong",
    "em",
    "blockquote",
    "br",
    "div",
    "a",
}
DIV_CLASS = {"card", "highlight", "quote-box", "story-box", "process-box", "closing", "qa-box"}
P_CLASS = {"q", "a"}

SYSTEM = """Rephrase this passage into a Kindle reading.

Write it in fresh sentences. Do not copy the source line by line, and do not summarize. Every concept in the passage stays: each teaching, explanation, example, story, name, number, question, and practice. If the source explains a point in several steps, keep those steps. Do not drop a concept to make the reading shorter. Do not invent a teaching. Keep the source order.

{language_rule}
{title_rule}

Shape, in the manner of a long class reading:
- <h2> when a new teaching begins. <h3> for a named sub-point already in the passage.
- Put that teaching’s explanation in <div class="card">, with a paragraph for each step of the explanation.
- Use <ol> or <ul> when the passage already lists steps. Keep each item’s explanation inside the item.
- <strong> for a term the passage treats as a name. <em> for a book title.
- <div class="quote-box"> only for a principle sentence, and the explanation around it stays in the card.
- A repeated closing chant may be <div class="closing">.

Return only HTML. No markdown, no commentary.
Allowed tags: h1, h2, h3, p, ul, ol, li, strong, em, blockquote, br, div, a.
Allowed div classes: card, highlight, quote-box, story-box, process-box, closing, qa-box.
"""

READING_CSS = """
body {
  margin: 0;
  font-family: Georgia, "Palatino Linotype", Palatino, serif;
  color: #3d2b1f;
  background: #f6efe6;
  line-height: 1.7;
}
.reading {
  box-sizing: border-box;
  max-width: 42em;
  margin: 0 auto;
  padding: 1.6em 1.2em 3em;
}
h1 {
  margin: 0 0 0.7em;
  font-size: 1.55em;
  font-weight: normal;
  line-height: 1.3;
  color: #3d2a18;
}
h2 {
  margin: 1.6em 0 0.45em;
  font-size: 1.15em;
  font-weight: normal;
  line-height: 1.35;
  color: #6e4a25;
  border-bottom: 1px solid rgba(186, 122, 58, 0.35);
  padding-bottom: 0.15em;
}
h3 {
  margin: 1em 0 0.35em;
  font-size: 1.02em;
  font-weight: normal;
  color: #4a3426;
}
p { margin: 0 0 0.85em; }
.card, .highlight, .process-box, .story-box, .qa-box {
  background: #fffdf8;
  border: 1px solid rgba(186, 122, 58, 0.28);
  border-radius: 12px;
  padding: 0.9em 1em 0.3em;
  margin: 0.4em 0 1em;
}
.highlight { background: rgba(255, 250, 240, 0.95); }
.quote-box {
  margin: 1em 0;
  padding: 0.7em 1em;
  background: #f0e8dc;
  border-left: 4px solid #c4a574;
  font-style: italic;
}
.qa-box { border-left: 4px solid #8b6914; }
.qa-box .q { font-weight: bold; font-style: normal; }
.closing {
  margin-top: 1.6em;
  text-align: center;
  font-size: 0.92em;
  color: #5c4033;
}
ul, ol { margin: 0 0 0.9em; padding-left: 1.3em; }
li { margin: 0 0 0.35em; }
a { color: #6e4a25; }
"""

class _Keep(HTMLParser):
    """Serialize the teaching and drop page chrome."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0
        self._skip_tags = {"script", "style", "header", "nav", "footer"}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag in self._skip_tags:
            self.skip += 1
            return
        if self.skip or tag in {"img", "link", "meta", "html", "head", "body"}:
            return
        if tag == "br":
            self.parts.append("<br>")
            return
        if tag not in ALLOWED and tag != "article":
            return
        if tag == "article":
            return
        self.parts.append(f"<{tag}>")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in self._skip_tags and self.skip:
            self.skip -= 1
            return
        if self.skip or tag in {"img", "link", "meta", "html", "head", "body", "article", "br"}:
            return
        if tag in ALLOWED:
            self.parts.append(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        if self.skip or not data.strip():
            return
        self.parts.append(html.escape(data))


class _Clean(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0
        self._anchors = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag in {"script", "style"}:
            self.skip += 1
            return
        if self.skip or tag not in ALLOWED:
            return
        if tag == "br":
            self.parts.append("<br>")
            return
        class_name = ""
        href = ""
        for key, value in attrs:
            if key == "class" and value:
                allowed = DIV_CLASS if tag == "div" else P_CLASS if tag == "p" else set()
                kept = [part for part in value.split() if part in allowed]
                if kept:
                    class_name = kept[0]
            if tag == "a" and key == "href" and value and value.startswith(("http://", "https://")):
                href = value
        if tag == "div" and class_name:
            self.parts.append(f'<div class="{class_name}">')
        elif tag == "p" and class_name:
            self.parts.append(f'<p class="{class_name}">')
        elif tag == "a" and href:
            self._anchors += 1
            self.parts.append(f'<a href="{html.escape(href, quote=True)}">')
        elif tag == "a":
            return
        else:
            self.parts.append(f"<{tag}>")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in {"script", "style"} and self.skip:
            self.skip -= 1
            return
        if self.skip or tag not in ALLOWED or tag == "br":
            return
        if tag == "a":
            if not self._anchors:
                return
            self._anchors -= 1
        self.parts.append(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        if self.skip or not data:
            return
        self.parts.append(html.escape(data))


def source_html(raw: str) -> str:
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"(?is)<(script|style)\b[^>]*>.*?</\1>", " ", text)
    parser = _Keep()
    parser.feed(text)
    fragment = re.sub(r"\s+", " ", "".join(parser.parts))
    fragment = re.sub(r">\s+<", ">\n<", fragment).strip()
    if len(fragment) < 40:
        raise BeautifyError("The HTML has no reading to shape.")
    if len(fragment) > MAX_CHARS:
        raise BeautifyError("This HTML is too long for one pass. Split it and try again.")
    return fragment


def word_count(text: str) -> int:
    plain = re.sub(r"(?is)<[^>]+>", " ", text)
    plain = re.sub(r"\s+", " ", plain).strip()
    return len(plain.split()) if plain else 0


def passage_chunks(source: str, limit: int = 700) -> list[str]:
    parts = re.split(r"(?<=</p>)|(?<=</h[1-3]>)|(?<=</li>)|(?<=</blockquote>)", source)
    groups: list[str] = []
    buf: list[str] = []
    count = 0
    for part in parts:
        if not part.strip():
            continue
        words = word_count(part)
        if buf and count + words > limit:
            groups.append("".join(buf))
            buf, count = [], 0
        buf.append(part)
        count += words
    if buf:
        groups.append("".join(buf))
    return groups or [source]


def clean_fragment(raw: str) -> str:
    text = raw.strip()
    text = re.sub(r"^```(?:html)?\s*", "", text, flags=re.I)
    text = re.sub(r"\s*```$", "", text)
    body = re.search(r"(?is)<body[^>]*>(.*)</body>", text)
    if body:
        text = body.group(1)
    parser = _Clean()
    parser.feed(text)
    fragment = "".join(parser.parts).strip()
    fragment = re.sub(r">\s+<", ">\n<", fragment)
    return fragment


def _output_rule(lang: str) -> str:
    if lang == "en":
        return (
            "Language: rephrase every heading and every sentence in English. "
            "Translate Kannada, Telugu, and Hindi fully. Do not copy a sentence in the source script. "
            "A personal name or a Sanskrit term may stay, with its English meaning when the passage explains it. "
            "Every concept from the passage remains."
        )
    if lang == "hi":
        return (
            "Language: rephrase every heading and every sentence in Hindi using Devanagari. "
            "Translate Kannada, Telugu, and English fully. Do not leave a paragraph in another script. "
            "A personal name may stay. Every concept from the passage remains."
        )
    return (
        "Language: rephrase in the source language. Do not translate. "
        "Every concept from the passage remains."
    )


def _script_counts(text: str) -> dict[str, int]:
    counts = {"kn": 0, "te": 0, "hi": 0, "latin": 0}
    for char in text:
        if "\u0c80" <= char <= "\u0cff":
            counts["kn"] += 1
        elif "\u0c00" <= char <= "\u0c7f":
            counts["te"] += 1
        elif "\u0900" <= char <= "\u097f":
            counts["hi"] += 1
        elif char.isascii() and char.isalpha():
            counts["latin"] += 1
    return counts


def _in_target_language(text: str, lang: str) -> bool:
    plain = re.sub(r"(?is)<[^>]+>", " ", text)
    counts = _script_counts(plain)
    letters = sum(counts.values()) or 1
    if lang == "en":
        foreign = counts["kn"] + counts["te"] + counts["hi"]
        return foreign / letters < 0.04 and counts["latin"] > foreign
    if lang == "hi":
        foreign = counts["kn"] + counts["te"]
        return counts["hi"] / letters > 0.6 and foreign / letters < 0.04
    if lang == "te":
        foreign = counts["kn"] + counts["hi"]
        return counts["te"] / letters > 0.6 and foreign / letters < 0.04
    return True


def _shape_passage(source: str, key: str, system: str, lang: str) -> str:
    ask = system
    best = ""
    for _ in range(2):
        fragment = clean_fragment(
            _gemini(source, key, ask, max_output_tokens=32768, temperature=0.2)
        )
        if word_count(fragment) > word_count(best):
            best = fragment
        if lang == "original" or _in_target_language(fragment, lang):
            return fragment
        if lang == "en":
            ask = (
                "The previous draft left Kannada, Telugu, or Hindi in the reading. "
                "Rephrase every heading and every sentence in English. Do not copy the source script. "
                "Keep every concept.\n\n"
                + system
            )
        else:
            ask = (
                "The previous draft left another language in the reading. "
                "Rephrase every heading and every sentence in Hindi Devanagari. "
                "Keep every concept.\n\n"
                + system
            )
    if lang != "original" and not _in_target_language(best, lang):
        raise BeautifyError("The reading stayed in the source language. Shape the same file again.")
    return best


def reading_document(fragment: str, title: str, lang: str = "original") -> str:
    if lang == "original":
        lang = language_of(fragment)
    return f"""<!DOCTYPE html>
<html lang="{html.escape(lang)}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(title)}</title>
  <style>{READING_CSS}</style>
</head>
<body>
  <main class="reading">
{fragment}
  </main>
</body>
</html>
"""


def document_title(fragment: str, source_name: str, title: str | None) -> str:
    given = (title or "").strip()
    if given:
        return given
    match = re.search(r"(?is)<h1[^>]*>(.*?)</h1>", fragment)
    if match:
        text = re.sub(r"<[^>]+>", "", match.group(1))
        text = html.unescape(text).strip()
        if text:
            return text
    stem = Path(source_name).stem.replace("-", " ").replace("_", " ").strip()
    return stem or "Reading"


def kindle_reading(raw: str, *, source_name: str = "reading.html", title: str | None = None, lang: str = "original") -> dict[str, str]:
    chosen = resolve_output_lang(lang)
    source = source_html(raw)
    key = api_key_from_env()
    if not key:
        raise BeautifyError("Add GEMINI_API_KEY to the .env file beside this project, then prepare the file again.")
    language_rule = _output_rule(chosen)
    pieces = passage_chunks(source)
    shaped: list[str] = []
    for index, piece in enumerate(pieces, start=1):
        print(f"Shaping {index} of {len(pieces)}…", file=sys.stderr, flush=True)
        title_rule = (
            "One <h1> may open the reading, taken from the passage. Do not invent a new subject."
            if index == 1
            else "Do not add an <h1>. This passage continues the same reading."
        )
        system = SYSTEM.format(language_rule=language_rule, title_rule=title_rule)
        shaped.append(_shape_passage(piece, key, system, chosen))
    fragment = "\n".join(part for part in shaped if part.strip())
    if not re.search(r"<h2\b", fragment, re.I):
        raise BeautifyError("The reading came back without its teachings. Try the same file again.")
    page_title = document_title(fragment, source_name, title)
    if title and not re.search(r"(?is)<h1\b", fragment):
        fragment = f"<h1>{html.escape(title.strip())}</h1>\n{fragment}"
    suffix = "" if chosen == "original" else f"-{chosen}"
    stem = Path(source_name).stem or "reading"
    return {
        "html": reading_document(fragment, page_title, chosen),
        "filename": f"{stem}-kindle{suffix}.html",
        "lang": chosen,
        "title": page_title,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Shape HTML into a Kindle reading that keeps every explanation.")
    parser.add_argument("html_file", type=Path)
    parser.add_argument("--title", default="")
    parser.add_argument("--lang", default="original", choices=("original", "en", "hi"))
    parser.add_argument("-o", "--output", type=Path)
    args = parser.parse_args(argv)
    raw = args.html_file.read_text(encoding="utf-8")
    try:
        result = kindle_reading(raw, source_name=args.html_file.name, title=args.title, lang=args.lang)
    except BeautifyError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    dest = args.output or Path(result["filename"])
    dest.write_text(result["html"], encoding="utf-8")
    print(dest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
