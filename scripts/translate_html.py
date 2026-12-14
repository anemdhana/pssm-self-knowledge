#!/usr/bin/env python3
"""Translate an HTML reading precisely into English or Hindi.

Headings, paragraphs, and lists stay. Each sentence follows the source context.

  python scripts/translate_html.py reading.html --lang en -o reading.html

Set GEMINI_API_KEY in a .env file next to this repository.
"""

from __future__ import annotations

import argparse
import html
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

from beautify_reading import BeautifyError, _gemini, api_key_from_env
from kindle_html import (
    ALLOWED,
    DIV_CLASS,
    MAX_CHARS,
    P_CLASS,
    _in_target_language,
    clean_fragment,
    document_title,
    passage_chunks,
    reading_document,
    word_count,
)

SYSTEM = """Translate this HTML. This is a precise translation, not a new reading.

Keep every tag, class, heading, paragraph, list item, name, number, example, and question. Do not add a heading. Do not merge or split paragraphs. Do not drop a sentence. Do not explain more than the source says. Do not summarize.

Say the same thing in the same context. Do not choose a looser word when the source is specific. A personal name stays. A Sanskrit term may stay when the source uses it as a name.

{language_rule}

Return only the translated HTML. No markdown, no commentary.
"""


class _KeepStructure(HTMLParser):
    """Keep the reading tags, including card classes, and drop page chrome."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0
        self._anchors = 0
        self._skip_tags = {"script", "style", "header", "nav", "footer", "button"}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag in self._skip_tags:
            self.skip += 1
            return
        if self.skip or tag in {"img", "link", "meta", "html", "head", "body", "article"}:
            return
        if tag == "br":
            self.parts.append("<br>")
            return
        if tag not in ALLOWED:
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
        if tag in self._skip_tags and self.skip:
            self.skip -= 1
            return
        if self.skip or tag in {"img", "link", "meta", "html", "head", "body", "article", "br"}:
            return
        if tag not in ALLOWED:
            return
        if tag == "a":
            if not self._anchors:
                return
            self._anchors -= 1
        self.parts.append(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        if self.skip or not data.strip():
            return
        self.parts.append(html.escape(data))


def source_html(raw: str) -> str:
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"(?is)<(script|style)\b[^>]*>.*?</\1>", " ", text)
    parser = _KeepStructure()
    parser.feed(text)
    fragment = re.sub(r"\s+", " ", "".join(parser.parts))
    fragment = re.sub(r">\s+<", ">\n<", fragment).strip()
    if len(fragment) < 40:
        raise BeautifyError("The HTML has no reading to translate.")
    if len(fragment) > MAX_CHARS:
        raise BeautifyError("This HTML is too long for one pass. Split it and try again.")
    return fragment


def _language_rule(lang: str) -> str:
    if lang == "en":
        return (
            "Language: write every heading and every sentence in English. "
            "Translate Kannada, Telugu, and Hindi fully. Do not copy a sentence in the source script."
        )
    if lang == "te":
        return (
            "Language: write every heading and every sentence in Telugu. "
            "Translate Kannada, Hindi, and English fully. Do not leave a paragraph in another script. "
            "A personal name may stay."
        )
    return (
        "Language: write every heading and every sentence in Hindi using Devanagari. "
        "Translate Kannada, Telugu, and English fully. Do not leave a paragraph in another script."
    )


def _blocks(text: str) -> int:
    return len(re.findall(r"(?i)<(?:p|h1|h2|h3|li|blockquote)\b", text))


def _target_lang(lang: str) -> str:
    chosen = (lang or "en").strip().lower()
    if chosen in ("english", "en-in", "en_us"):
        chosen = "en"
    elif chosen in ("hindi", "hin", "hi-in"):
        chosen = "hi"
    elif chosen in ("telugu", "te-in", "tel"):
        chosen = "te"
    if chosen not in ("en", "hi", "te"):
        raise BeautifyError("Choose English, Hindi, or Telugu for the translation.")
    return chosen


_LANG_NAME = {"en": "English", "hi": "Hindi", "te": "Telugu"}


class _Balance(HTMLParser):
    """Drop a closing tag that has no open tag, so it cannot close the page."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.stack: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag == "br":
            self.parts.append("<br>")
            return
        rendered = "".join(
            f' {key}="{html.escape(value, quote=True)}"'
            for key, value in attrs
            if value is not None
        )
        self.parts.append(f"<{tag}{rendered}>")
        self.stack.append(tag)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "br" or tag not in self.stack:
            return
        while self.stack:
            opened = self.stack.pop()
            self.parts.append(f"</{opened}>")
            if opened == tag:
                break

    def handle_data(self, data: str) -> None:
        if data.strip() in {"‹", "›"}:
            return
        self.parts.append(html.escape(data))

    def close(self) -> None:
        super().close()
        while self.stack:
            self.parts.append(f"</{self.stack.pop()}>")


def _balance_fragment(fragment: str) -> str:
    parser = _Balance()
    parser.feed(fragment)
    parser.close()
    return "".join(parser.parts).strip()


def _translate_piece(source: str, key: str, system: str, lang: str) -> str:
    name = _LANG_NAME[lang]
    passage = f"Translate this HTML into {name}. Do not keep the source script.\n\n{source}"
    ask = system
    best = ""
    best_score = -1
    needed = max(1, _blocks(source))
    for _ in range(2):
        fragment = clean_fragment(
            _gemini(passage, key, ask, max_output_tokens=32768, temperature=0.1)
        )
        translated = _in_target_language(fragment, lang)
        kept = _blocks(fragment) >= needed
        score = (1_000_000 if translated else 0) + (100_000 if kept else 0) + _blocks(fragment)
        if score > best_score:
            best, best_score = fragment, score
        if translated and kept:
            return fragment
        ask = (
            f"The previous draft was not {name}. "
            f"Translate every sentence into {name}. Do not copy the source script. "
            "Keep every tag and every sentence.\n\n"
            + system
        )
    if not _in_target_language(best, lang):
        raise BeautifyError("The translation stayed in the source language. Translate the same file again.")
    if _blocks(best) < needed:
        raise BeautifyError("The translation dropped part of the reading. Translate the same file again.")
    return best


def translate_reading(
    raw: str,
    *,
    source_name: str = "reading.html",
    title: str | None = None,
    lang: str = "en",
) -> dict[str, str]:
    chosen = _target_lang(lang)
    source = source_html(raw)
    key = api_key_from_env()
    if not key:
        raise BeautifyError("Add GEMINI_API_KEY to the .env file beside this project, then translate the file again.")
    system = SYSTEM.format(language_rule=_language_rule(chosen))
    pieces = passage_chunks(source, limit=450)
    translated: list[str] = []
    for index, piece in enumerate(pieces, start=1):
        print(f"Translating {index} of {len(pieces)}…", file=sys.stderr, flush=True)
        translated.append(_translate_piece(piece, key, system, chosen))
    fragment = _balance_fragment("\n".join(part for part in translated if part.strip()))
    if word_count(fragment) < 20:
        raise BeautifyError("The translation came back empty. Translate the same file again.")
    page_title = document_title(fragment, source_name, title)
    if title and not re.search(r"(?is)<h1\b", fragment):
        fragment = f"<h1>{html.escape(title.strip())}</h1>\n{fragment}"
    stem = Path(source_name).stem or "reading"
    return {
        "html": reading_document(fragment, page_title, chosen),
        "filename": f"{stem}-precise-{chosen}.html",
        "lang": chosen,
        "title": page_title,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Translate HTML precisely, keeping the source context.")
    parser.add_argument("html_file", type=Path)
    parser.add_argument("--title", default="")
    parser.add_argument("--lang", default="en", choices=("en", "hi", "te"))
    parser.add_argument("-o", "--output", type=Path)
    args = parser.parse_args(argv)
    raw = args.html_file.read_text(encoding="utf-8")
    try:
        result = translate_reading(raw, source_name=args.html_file.name, title=args.title, lang=args.lang)
    except BeautifyError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    dest = args.output or Path(result["filename"])
    dest.write_text(result["html"], encoding="utf-8")
    print(dest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
