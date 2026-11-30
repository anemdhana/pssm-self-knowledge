#!/usr/bin/env python3
"""Newsletter card and Read more from a list of class transcripts.

Uses the same Gemini path as beautify_reading.py.

  python scripts/series_summary.py a.txt b.txt --title "Patriji Jnana Saaram"
  python scripts/series_summary.py a.txt b.txt --lang en -o series.html

The card stays at or under 75 words. The Read more ceiling follows the
weight of the series: about 32 words a class, the density of the 287-word
Devi Navaratri sample, with a floor of 140 and a cap of 450. The Read more
must land in the top of that ceiling, at least 90 percent of it. Every
class is stated once, in the order the files were given.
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

CARD_LIMIT = 75
WORDS_PER_CLASS = 32
READ_FLOOR = 140
READ_CAP = 450
NOTE_LIMIT = 120
NOTE_KEEP = 180
MAX_CLASSES = 30

_MARKER = re.compile(r"(?im)^\s*(?:#{1,3}\s*|\*\*)?(CARD|READMORE|READ MORE)(?:\*\*)?\s*$")


def word_count(text: str) -> int:
    return len([word for word in text.split() if word])


def read_ceiling(class_count: int) -> int:
    """Read more ceiling from series weight. Nine classes land near 288 words."""
    count = max(1, class_count)
    return min(READ_CAP, max(READ_FLOOR, WORDS_PER_CLASS * count))


def read_minimum(ceiling: int) -> int:
    """Stay near the ceiling. A short draft that only names each class is too thin."""
    return max(1, (ceiling * 9) // 10)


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
    if points:
        length = (
            "Cover every important teaching in this class. "
            "Give each teaching its own paragraph, in the order given.\n"
            "Separate the paragraphs with a blank line. Start each paragraph with its number: 1. 2. 3.\n"
            f"Each paragraph is about {WORDS_PER_CLASS} words and develops that teaching.\n"
            "Do not merge the teachings into one paragraph. Do not stop after the first teaching.\n"
            f"At most {READ_CAP} words."
        )
    else:
        length = f"Length: at most {NOTE_LIMIT} words. One or two short paragraphs."
    return f"""Write a newsletter note for ONE class from this transcript.

Third person. Do not invent teachings or events that are not in the transcript.
Do not name the speaker, host, or volunteer. Do not write that someone said or explained the teaching. Write the teaching itself.
Ignore timestamps, the host welcome, the meditation, and the closing question session. Keep a question that is part of the teaching.
State the teaching of this class.
{_language_rule_for(lang)}
{length}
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
    """One class highlight. A short note is kept as-is when the language stays original.

    points=True keeps every important teaching of a single class, one paragraph each.
    """
    output_lang = resolve_output_lang(lang)
    cleaned = normalize_captions(text)
    if not cleaned:
        raise BeautifyError(f"{name} is empty.")
    if not points and output_lang == "original" and word_count(cleaned) <= NOTE_KEEP:
        return cleaned
    key = (api_key or "").strip() or api_key_from_env()
    if not key:
        raise BeautifyError(
            "Set GEMINI_API_KEY in .env. A free key is at https://aistudio.google.com/apikey"
        )
    user = f"Class transcript:\n\n{cleaned}"
    prompt = _note_prompt(output_lang, points=points)
    note = _plain(_gemini(user, key, prompt))
    ceiling = READ_CAP if points else NOTE_KEEP
    target = READ_CAP if points else NOTE_LIMIT
    if word_count(note) > ceiling:
        keep = (
            "Keep every teaching as its own numbered paragraph."
            if points
            else "Keep the teaching."
        )
        note = _plain(
            _gemini(
                f"This note is {word_count(note)} words. Rewrite it under {target} words. "
                f"{keep} Do not add anything.\n\n{note}",
                key,
                prompt,
            )
        )
    if not note:
        raise BeautifyError(f"{name} did not return a note.")
    return note


def _series_prompt(
    lang: str,
    read_limit: int,
    read_min: int,
    class_count: int,
    *,
    unit: str = "class",
) -> str:
    per_min = max(12, read_min // max(1, class_count))
    per_max = max(per_min, read_limit // max(1, class_count))
    if unit == "teaching":
        source = (
            "The blocks are the teachings of one class, in the order given. "
            "State each teaching once in the Read more.\n"
            f"The Read more is exactly {class_count} paragraphs, one per teaching, in order.\n"
            f"Each paragraph is {per_min} to {per_max} words and develops that teaching from the notes.\n"
            "Do not call the teachings separate classes.\n"
            "One short sentence per teaching is too thin."
        )
    else:
        source = (
            "Keep the classes in the order given. State each class once in the Read more.\n"
            f"The Read more is exactly {class_count} paragraphs, one per class, in order.\n"
            f"Each paragraph is {per_min} to {per_max} words and develops that class's important point from the notes.\n"
            "One short sentence per class is too thin."
        )
    return f"""You are writing one newsletter series block from several class notes.

Third person. Do not invent teachings or events that are not in the notes.
Do not name any speaker, host, or volunteer. Do not write that a person said, explained, or taught the point. Write the teaching itself.
{source}
The card is an invitation. It does not list every teaching. Write the card in the same language as the Read more.
The Read more total must be at least {read_min} words and at most {read_limit} words.
Do not add filler that is not in the notes.
{_language_rule_for(lang)}
Return exactly this shape, with these two marker lines and nothing else:

CARD
<one paragraph, at most {CARD_LIMIT} words>

READMORE
<{class_count} paragraphs, each {per_min} to {per_max} words, no headings>
"""


def _ask_series(
    user: str,
    key: str,
    lang: str,
    read_limit: int,
    read_min: int,
    class_count: int,
    *,
    unit: str = "class",
) -> tuple[str, str]:
    system = _series_prompt(lang, read_limit, read_min, class_count, unit=unit)
    raw = _gemini(user, key, system)
    try:
        return split_card_and_readmore(raw)
    except BeautifyError:
        raw = _gemini(
            "Return only the CARD and READMORE blocks. Cover every block.\n\n" + raw,
            key,
            system,
        )
        return split_card_and_readmore(raw)


def summarize_notes(
    notes: list[dict[str, str]],
    *,
    title: str = "",
    lang: str = "original",
    api_key: str | None = None,
) -> dict[str, str | int]:
    """Build the card and Read more from class notes already in hand."""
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
    unit = "class"
    if len(cleaned) == 1:
        teachings = split_teachings(cleaned[0][1])
        if len(teachings) >= 2:
            cleaned = [(f"teaching-{index}", part) for index, part in enumerate(teachings, start=1)]
            unit = "teaching"
    if len(cleaned) > MAX_CLASSES:
        raise BeautifyError(f"Add at most {MAX_CLASSES} transcripts.")
    key = (api_key or "").strip() or api_key_from_env()
    if not key:
        raise BeautifyError(
            "Set GEMINI_API_KEY in .env. A free key is at https://aistudio.google.com/apikey"
        )
    label = "Teaching" if unit == "teaching" else "Class"
    piece = "teaching" if unit == "teaching" else "class"
    pieces = "teachings" if unit == "teaching" else "classes"
    blocks = []
    for index, (name, text) in enumerate(cleaned, start=1):
        blocks.append(f"--- {label} {index} ---\n{text}")
    ceiling = read_ceiling(len(cleaned))
    minimum = read_minimum(ceiling)
    user = (
        f"There are {len(cleaned)} {pieces}. "
        f"The Read more must be at least {minimum} words and at most {ceiling} words. "
        f"Develop the important point of every {piece} once, in this order.\n\n"
        + "\n\n".join(blocks)
    )
    class_count = len(cleaned)
    per_min = max(12, minimum // class_count)
    per_max = max(per_min, ceiling // class_count)
    card, read_more = _ask_series(
        user, key, output_lang, ceiling, minimum, class_count, unit=unit
    )
    for _ in range(3):
        card_words_now = word_count(card)
        read_words_now = word_count(read_more)
        if card_words_now <= CARD_LIMIT and minimum <= read_words_now <= ceiling:
            break
        print(
            f"Read more {read_words_now} words, rewriting toward {minimum}–{ceiling}…",
            file=sys.stderr,
            flush=True,
        )
        if read_words_now < minimum:
            guidance = (
                f"The Read more is only {read_words_now} words. "
                f"Write {class_count} paragraphs of {per_min} to {per_max} words each. "
                f"The total must be {minimum} to {ceiling} words. "
                f"Expand every thin paragraph from the notes. Do not name speakers. Do not invent teachings."
            )
        elif read_words_now > ceiling:
            guidance = (
                f"The Read more is {read_words_now} words. "
                f"Rewrite it as {class_count} paragraphs of {per_min} to {per_max} words each, "
                f"total {minimum} to {ceiling} words. Keep every {piece}'s point. Do not add teachings."
            )
        else:
            guidance = f"The card is {card_words_now} words. Keep it at or under {CARD_LIMIT} words."
        card, read_more = _ask_series(
            f"{guidance}\n\nCARD\n{card}\n\nREADMORE\n{read_more}\n\n{user}",
            key,
            output_lang,
            ceiling,
            minimum,
            class_count,
            unit=unit,
        )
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
    if card_words > CARD_LIMIT or read_words > ceiling or read_words < minimum:
        warning = (
            f"Card {card_words} words (limit {CARD_LIMIT}). "
            f"Read more {read_words} words (range {minimum}–{ceiling})."
        )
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
        "read_minimum": minimum,
        "read_ceiling": ceiling,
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
    print(
        f"card {result['card_words']}  read more {result['read_words']}  "
        f"range {result['read_minimum']}–{result['read_ceiling']}"
    )
    if result["warning"]:
        print(result["warning"], file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
