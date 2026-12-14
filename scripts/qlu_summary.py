#!/usr/bin/env python3
"""QLU newsletter card and Read more.

The card stays at or under 75 words. The Read more covers every teaching
and lands between 1200 and 1500 words, close to 1500.

  python scripts/qlu_summary.py class-01.txt class-02.txt --title "పత్రీజీ జ్ఞానసారం"
  python scripts/qlu_summary.py class-01.txt --title "దీపావళి" -o diwali.html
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
    api_key_from_env,
    normalize_captions,
    reading_document,
)
from series_summary import (
    _language_rule_for,
    _paragraphs_html,
    _plain,
    block_headings,
    resolve_output_lang,
    split_card_and_readmore,
    split_teachings,
    word_count,
)

CARD_LIMIT = 75
READ_FLOOR = 1200
READ_CAP = 1500
NOTE_LIMIT = 280
NOTE_KEEP = 180
MAX_CLASSES = 30
_LATIN_WORD = re.compile(r"[A-Za-z]{2,}")
TELUGU_WORDS = (
    "When the writing is Telugu, the card and the Read more use Telugu words only. "
    "Do not leave an English word in English letters. Write its meaning in Telugu. "
    "For example, write give and take as ఇవ్వడం మరియు తీసుకోవడం, not as give and take."
)


def english_letters(text: str) -> list[str]:
    found: list[str] = []
    for word in _LATIN_WORD.findall(text):
        if word not in found:
            found.append(word)
    return found


def read_ceiling(class_count: int) -> int:
    """QLU Read more stops at 1500 words."""
    return READ_CAP


def read_minimum(ceiling: int) -> int:
    """Stay close to the ceiling. 1500 words asks for at least 1200."""
    return READ_FLOOR if ceiling == READ_CAP else max(1, (ceiling * 9) // 10)


def _note_prompt(lang: str, *, points: bool = False) -> str:
    if points:
        length = (
            "Cover every important teaching in this class. Do not drop one.\n"
            "Give each teaching its own paragraph, in the order given. "
            "State the teaching itself, not a label for it.\n"
            "Separate the paragraphs with a blank line. Start each paragraph with its number: 1. 2. 3.\n"
            "Do not merge the teachings into one paragraph. Do not stop after the first teaching.\n"
            f"Develop each teaching. Stay at or under {READ_CAP} words."
        )
    else:
        length = (
            "Cover every important teaching in enough detail to retell it. Do not drop one.\n"
            f"A one-line label is too thin. Use up to {NOTE_LIMIT} words. Do not pad past the teaching."
        )
    return f"""Write a QLU newsletter note for ONE class from this transcript.

Third person. Do not invent teachings or events that are not in the transcript.
Do not name the speaker, host, or volunteer. Do not write that someone said or explained the teaching. Write the teaching itself.
Ignore timestamps, the host welcome, the guided meditation and its breath instructions, and the closing question session. Keep a question that is part of the teaching.
State the teaching of this class.
{_language_rule_for(lang)}
{TELUGU_WORDS}
{length}
No title, no headings, no markdown, no commentary.
"""


def note_from_transcript(
    text: str,
    name: str = "class.txt",
    *,
    lang: str = "original",
    api_key: str | None = None,
    points: bool = False,
) -> str:
    """One class note. A single class keeps every teaching in its own paragraph."""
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
    prompt = _note_prompt(output_lang, points=points)
    note = _plain(_gemini(f"Class transcript:\n\n{cleaned}", key, prompt))
    ceiling = READ_CAP if points else NOTE_LIMIT
    if word_count(note) > ceiling:
        keep = (
            "Keep every teaching as its own numbered paragraph."
            if points
            else "Keep every teaching."
        )
        note = _plain(
            _gemini(
                f"This note is {word_count(note)} words. Rewrite it under {ceiling} words. "
                f"{keep} Do not add anything.\n\n{note}",
                key,
                prompt,
            )
        )
    if not note:
        raise BeautifyError(f"{name} did not return a note.")
    leftover = english_letters(note)
    if leftover and output_lang == "original":
        note = _plain(
            _gemini(
                "These words are still in English letters: "
                + ", ".join(leftover)
                + ". Write each meaning in Telugu. Keep every teaching. Do not add anything.\n\n"
                + note,
                key,
                prompt,
            )
        ) or note
    return note


def _series_prompt(lang: str, read_limit: int, read_min: int, class_count: int, *, unit: str) -> str:
    if unit == "teaching":
        source = (
            "The blocks are the teachings of one class, in the order given.\n"
            f"The Read more is exactly {class_count} paragraphs, one per teaching, in order.\n"
            "Write each teaching itself. Do not reduce it to a label. Do not drop one.\n"
            "Do not call the teachings separate classes."
        )
    else:
        source = (
            "Keep the classes in the order given.\n"
            f"The Read more is exactly {class_count} paragraphs, one per class, in order.\n"
            "Write each class's teaching itself. Do not reduce it to a label. Do not drop one."
        )
    return f"""You are writing one QLU newsletter block from class notes.

Third person. Do not invent teachings or events that are not in the notes.
Do not name any speaker, host, or volunteer. Do not write that a person said, explained, or taught the point. Write the teaching itself.
{source}
The card is an invitation. It does not list every teaching. Write the card in the same language as the Read more.
The Read more is {read_min} to {read_limit} words and comes close to {read_limit}.
Use that room to cover every teaching from the notes. Do not drop one. Do not invent teachings. Do not add filler.
{TELUGU_WORDS}
The card and the Read more both follow that rule.
{_language_rule_for(lang)}
Return exactly this shape, with these two marker lines and nothing else:

CARD
<one paragraph, at most {CARD_LIMIT} words>

READMORE
<{class_count} paragraphs, one per block, no headings>
"""


def _ask(user: str, key: str, lang: str, read_limit: int, read_min: int, class_count: int, *, unit: str) -> tuple[str, str]:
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
    """Build the QLU card and Read more from class notes already in hand."""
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
    blocks = [f"--- {label} {index} ---\n{text}" for index, (_name, text) in enumerate(cleaned, start=1)]
    ceiling = read_ceiling(len(cleaned))
    minimum = read_minimum(ceiling)
    user = (
        f"There are {len(cleaned)} {pieces}. "
        f"Cover every {piece}. The Read more is {minimum} to {ceiling} words "
        f"and comes close to {ceiling}.\n\n"
        + "\n\n".join(blocks)
    )
    class_count = len(cleaned)
    card, read_more = _ask(user, key, output_lang, ceiling, minimum, class_count, unit=unit)
    for _ in range(3):
        card_words_now = word_count(card)
        read_words_now = word_count(read_more)
        read_parts = [part for part in re.split(r"\n\s*\n", read_more.strip()) if part.strip()]
        missing = len(read_parts) < class_count
        if card_words_now <= CARD_LIMIT and minimum <= read_words_now <= ceiling and not missing:
            break
        print(
            f"Read more {read_words_now} words, {len(read_parts)} paragraphs, band {minimum}–{ceiling}…",
            file=sys.stderr,
            flush=True,
        )
        if read_words_now < minimum or missing:
            guidance = (
                f"The Read more is {read_words_now} words in {len(read_parts)} paragraphs. "
                f"Write exactly {class_count} paragraphs. "
                f"Bring it into {minimum}–{ceiling} words, close to {ceiling}, "
                f"by developing every {piece} from the notes. Do not drop one. Do not invent."
            )
        elif read_words_now > ceiling:
            guidance = (
                f"The Read more is {read_words_now} words. "
                f"Bring it into {minimum}–{ceiling} words without dropping a {piece}. Do not add filler."
            )
        else:
            guidance = f"The card is {card_words_now} words. Keep it at or under {CARD_LIMIT} words."
        card, read_more = _ask(
            f"{guidance}\n\nCARD\n{card}\n\nREADMORE\n{read_more}\n\n{user}",
            key,
            output_lang,
            ceiling,
            minimum,
            class_count,
            unit=unit,
        )
    leftover = english_letters(f"{card}\n{read_more}")
    if leftover and output_lang == "original":
        print(
            "English letters remain: " + ", ".join(leftover) + ". Writing them in Telugu…",
            file=sys.stderr,
            flush=True,
        )
        card, read_more = _ask(
            "These words are still in English letters: "
            + ", ".join(leftover)
            + ". Write each meaning in Telugu in both the card and the Read more. "
            + "Keep every teaching. Keep the same shape.\n\n"
            + f"CARD\n{card}\n\nREADMORE\n{read_more}\n\n{user}",
            key,
            output_lang,
            ceiling,
            minimum,
            class_count,
            unit=unit,
        )
    series_title = title.strip() or "QLU summary"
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
    card_words = word_count(card)
    read_words = word_count(read_more)
    warning = ""
    still_english = english_letters(f"{card}\n{read_more}") if output_lang == "original" else []
    if card_words > CARD_LIMIT or read_words > ceiling or read_words < minimum or still_english:
        warning = (
            f"Card {card_words} words (limit {CARD_LIMIT}). "
            f"Read more {read_words} words (band {minimum}–{ceiling})."
        )
        if still_english:
            warning += " English letters remain: " + ", ".join(still_english) + "."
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
    """Note each transcript, then write the QLU card and Read more."""
    output_lang = resolve_output_lang(lang)
    if not files:
        raise BeautifyError("Add at least one transcript.")
    if len(files) > MAX_CLASSES:
        raise BeautifyError(f"Add at most {MAX_CLASSES} transcripts.")
    key = (api_key or "").strip() or api_key_from_env()
    single = len(files) == 1
    notes = [
        {
            "name": name,
            "text": note_from_transcript(text, name, lang=output_lang, api_key=key, points=single),
        }
        for name, text in files
    ]
    return summarize_notes(notes, title=title, lang=output_lang, api_key=key)


def _slug(title: str) -> str:
    slug = re.sub(r"[^\w]+", "-", title, flags=re.UNICODE).strip("-")
    return (slug[:80] or "qlu")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="QLU card and Read more from a list of transcripts")
    parser.add_argument("transcripts", nargs="+", type=Path, help="Caption or note .txt files, in class order")
    parser.add_argument("--title", default="", help="Series or class title for the heading")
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
        f"band {result['read_minimum']}–{result['read_ceiling']}"
    )
    if result["warning"]:
        print(result["warning"], file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
