#!/usr/bin/env python3
"""Newsletter card and Read more from a list of class transcripts.

Uses the same Gemini path as beautify_reading.py.

  python scripts/series_summary.py a.txt b.txt --title "Patriji Jnana Saaram"
  python scripts/series_summary.py a.txt b.txt --lang en -o series.html

The Series tab rephrases each session into a reading. It keeps the
original context and does not follow a word count. Every class stays
in the order the files were given. The word-count card and Read more
belong to qlu_summary.py.
"""

from __future__ import annotations

import argparse
import html
import re
import sys
from pathlib import Path

from beautify_reading import (
    BeautifyError,
    _gemini,
    _language_rule,
    api_key_from_env,
    normalize_captions,
    reading_document,
    resolve_output_lang,
)

MAX_CLASSES = 30

_MARKER = re.compile(r"(?im)^\s*(?:#{1,3}\s*|\*\*)?(CARD|READMORE|READ MORE)(?:\*\*)?\s*$")


def word_count(text: str) -> int:
    return len([word for word in text.split() if word])


def read_ceiling(class_count: int) -> int:
    """Series follows the session. There is no word ceiling."""
    return 0


def read_minimum(ceiling: int) -> int:
    """Series follows the session. There is no word floor."""
    return 0


def _plain(raw: str) -> str:
    text = raw.strip()
    text = re.sub(r"^```(?:\w+)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _language_rule_for(lang: str) -> str:
    rule = _language_rule(lang)
    if lang == "original":
        rule += (
            "\nWhen the transcripts are Telugu, write Telugu script only. "
            "Do not write English sentences. A spoken English term may stay in Telugu script.\n"
        )
    return rule


def _paragraphs_html(text: str) -> str:
    chunks = [part.strip() for part in re.split(r"\n\s*\n", text.strip()) if part.strip()]
    if not chunks and text.strip():
        chunks = [text.strip()]
    return "\n".join(f"<p>{html.escape(part)}</p>" for part in chunks)


def block_headings(lang: str, sample: str) -> tuple[str, str]:
    if lang == "en":
        return "Card", "Read more"
    if lang == "hi":
        return "कार्ड", "और पढ़ें"
    telugu = sum(1 for char in sample if "\u0c00" <= char <= "\u0c7f")
    kannada = sum(1 for char in sample if "\u0c80" <= char <= "\u0cff")
    devanagari = sum(1 for char in sample if "\u0900" <= char <= "\u097f")
    if telugu and telugu >= kannada and telugu >= devanagari:
        return "కార్డు", "ఇంకా చదవండి"
    if kannada and kannada >= devanagari:
        return "ಕಾರ್ಡ್", "ಇನ್ನಷ್ಟು ಓದಿ"
    if devanagari:
        return "कार्ड", "और पढ़ें"
    return "Card", "Read more"


def split_card_and_readmore(raw: str) -> tuple[str, str]:
    text = _plain(raw)
    parts: dict[str, list[str]] = {"card": [], "read": []}
    bucket: str | None = None
    for line in text.splitlines():
        match = _MARKER.match(line.strip())
        if match:
            label = match.group(1).upper().replace(" ", "")
            bucket = "card" if label == "CARD" else "read"
            continue
        if bucket:
            parts[bucket].append(line)
    card = "\n".join(parts["card"]).strip()
    read = "\n".join(parts["read"]).strip()
    if not card or not read:
        raise BeautifyError("The summary did not return a card and a Read more block.")
    return card, read


def _note_prompt(lang: str, *, points: bool = False) -> str:
    return f"""Rephrase ONE class transcript into a reading.

Keep the original context of the session. Include every teaching, example, and step that carries the meaning, in the order given.
Write the teaching itself. A label is too thin.
Do not follow a word count. Use as many paragraphs as the session needs, one paragraph for each teaching.
Do not invent teachings or events. Do not add filler.
Do not name the speaker, host, or volunteer. Do not write that someone said or explained the teaching.
Ignore timestamps, the host welcome, the guided meditation and its breath instructions, and the closing question session. Keep a question that is part of the teaching.
{_language_rule_for(lang)}
No title, no headings, no markdown, no commentary.
"""


def split_teachings(text: str) -> list[str]:
    """Split one class note into its teachings. A single block stays one teaching."""
    numbered: list[str] = []
    current: list[str] = []
    marker = re.compile(r"^\s*(?:\d+[\).:]|[-*•])\s+\S")
    for line in text.splitlines():
        if marker.match(line):
            if current:
                numbered.append(" ".join(current).strip())
            current = [re.sub(r"^\s*(?:\d+[\).:]|[-*•])\s+", "", line).strip()]
        elif current and line.strip():
            current.append(line.strip())
        elif current and not line.strip():
            numbered.append(" ".join(current).strip())
            current = []
    if current:
        numbered.append(" ".join(current).strip())
    numbered = [part for part in numbered if part]
    if len(numbered) >= 2:
        return numbered
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", text.strip()) if part.strip()]
    if len(paragraphs) >= 2:
        return paragraphs
    text = text.strip()
    return [text] if text else []


def note_from_transcript(
    text: str,
    name: str = "class.txt",
    *,
    lang: str = "original",
    api_key: str | None = None,
    points: bool = False,
) -> str:
    """Rephrase one class. Length follows the session."""
    output_lang = resolve_output_lang(lang)
    cleaned = normalize_captions(text)
    if not cleaned:
        raise BeautifyError(f"{name} is empty.")
    key = (api_key or "").strip() or api_key_from_env()
    if not key:
        raise BeautifyError(
            "Set GEMINI_API_KEY in .env. A free key is at https://aistudio.google.com/apikey"
        )
    prompt = _note_prompt(output_lang, points=points)
    note = _plain(_gemini(f"Class transcript:\n\n{cleaned}", key, prompt))
    if not note:
        raise BeautifyError(f"{name} did not return a note.")
    return note


def _card_prompt(lang: str) -> str:
    return f"""Write a short invitation to the reading below.
One paragraph. It does not retell the session and it does not list every teaching.
Do not follow a word count. Do not add filler.
Do not name the speaker, host, or volunteer.
Write in the same language as the reading.
{_language_rule_for(lang)}
Return only the invitation paragraph. No title, no heading, no marker.
"""


def _ask_card(reading: str, key: str, lang: str) -> str:
    card = _plain(_gemini(reading, key, _card_prompt(lang)))
    if not card:
        raise BeautifyError("The summary did not return a card.")
    return card


def summarize_notes(
    notes: list[dict[str, str]],
    *,
    title: str = "",
    lang: str = "original",
    api_key: str | None = None,
) -> dict[str, str | int]:
    """Join the rephrased sessions, then write a short invitation."""
    output_lang = resolve_output_lang(lang)
    cleaned: list[tuple[str, str]] = []
    for index, item in enumerate(notes, start=1):
        name = (item.get("name") or f"class-{index}.txt").strip() or f"class-{index}.txt"
        text = (item.get("text") or "").strip()
        if not text:
            raise BeautifyError(f"{name} is empty.")
        cleaned.append((name, text))
    if not cleaned:
        raise BeautifyError("Add at least one transcript.")
    if len(cleaned) > MAX_CLASSES:
        raise BeautifyError(f"Add at most {MAX_CLASSES} transcripts.")
    key = (api_key or "").strip() or api_key_from_env()
    if not key:
        raise BeautifyError(
            "Set GEMINI_API_KEY in .env. A free key is at https://aistudio.google.com/apikey"
        )
    read_more = "\n\n".join(text for _name, text in cleaned)
    card = _ask_card(read_more, key, output_lang)
    series_title = title.strip() or "Series summary"
    sample = f"{card}\n{read_more}"
    card_label, read_label = block_headings(output_lang, sample)
    fragment = (
        f"<h1>{html.escape(series_title)}</h1>\n"
        f"<h2>{html.escape(card_label)}</h2>\n"
        f"{_paragraphs_html(card)}\n"
        f"<h2>{html.escape(read_label)}</h2>\n"
        f"{_paragraphs_html(read_more)}\n"
    )
    page = reading_document(fragment, series_title)
    markdown = (
        f"# {series_title}\n\n"
        f"## {card_label}\n\n"
        f"{card.strip()}\n\n"
        f"## {read_label}\n\n"
        f"{read_more.strip()}\n"
    )
    warning = ""
    card_words = word_count(card)
    read_words = word_count(read_more)
    stem = _slug(series_title) + "-card-and-read-more"
    if output_lang == "en":
        stem += "-en"
    elif output_lang == "hi":
        stem += "-hi"
    return {
        "html": page,
        "markdown": markdown,
        "filename": stem + ".html",
        "markdown_filename": stem + ".md",
        "card_words": card_words,
        "read_words": read_words,
        "read_minimum": 0,
        "read_ceiling": 0,
        "warning": warning,
        "title": series_title,
    }


def summarize_transcripts(
    files: list[tuple[str, str]],
    *,
    title: str = "",
    lang: str = "original",
    api_key: str | None = None,
) -> dict[str, str | int]:
    """Note each transcript, then write the card and Read more."""
    output_lang = resolve_output_lang(lang)
    if not files:
        raise BeautifyError("Add at least one transcript.")
    if len(files) > MAX_CLASSES:
        raise BeautifyError(f"Add at most {MAX_CLASSES} transcripts.")
    key = (api_key or "").strip() or api_key_from_env()
    single = len(files) == 1
    notes = []
    for name, text in files:
        notes.append(
            {
                "name": name,
                "text": note_from_transcript(
                    text, name, lang=output_lang, api_key=key, points=single
                ),
            }
        )
    return summarize_notes(notes, title=title, lang=output_lang, api_key=key)


def _slug(title: str) -> str:
    slug = re.sub(r"[^\w]+", "-", title, flags=re.UNICODE).strip("-")
    return (slug[:80] or "series")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Card and Read more from a list of transcripts")
    parser.add_argument("transcripts", nargs="+", type=Path, help="Caption or note .txt files, in class order")
    parser.add_argument("--title", default="", help="Series title for the heading")
    parser.add_argument("--lang", choices=("original", "en", "hi"), default="original")
    parser.add_argument("-o", "--output", type=Path, help="HTML file to write (Markdown is written beside it)")
    args = parser.parse_args(argv)
    files: list[tuple[str, str]] = []
    for path in args.transcripts:
        if not path.is_file():
            print(f"No such file: {path}", file=sys.stderr)
            return 1
        files.append((path.name, path.read_text(encoding="utf-8")))
    try:
        result = summarize_transcripts(files, title=args.title, lang=args.lang)
    except BeautifyError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    output = args.output or Path(str(result["filename"]))
    output.write_text(str(result["html"]), encoding="utf-8", newline="\n")
    markdown_path = output.with_suffix(".md")
    markdown_path.write_text(str(result["markdown"]), encoding="utf-8", newline="\n")
    print(output)
    print(markdown_path)
    print(f"card {result['card_words']}  read more {result['read_words']}")
    if result["warning"]:
        print(result["warning"], file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
