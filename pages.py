"""Render one set of readings for the local server and for GitHub Pages."""

from __future__ import annotations

import html
import json
import os
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONTENT = ROOT / "content"
STATIC = ROOT / "static"
CATALOG = ROOT / "site.json"


def load_catalog() -> dict:
    return json.loads(CATALOG.read_text(encoding="utf-8"))


def split_legacy_html(text: str) -> dict:
    """Pull the unique reading out of a full copied page."""

    def grab(pattern: str) -> str:
        import re

        match = re.search(pattern, text, re.S)
        return match.group(1).strip() if match else ""

    lang = grab(r'<html lang="([^"]+)"') or "en"
    return {
        "lang": lang,
        "title": grab(r"<title>(.*?)</title>"),
        "h1": grab(r"<h1>(.*?)</h1>"),
        "eyebrow": grab(r'<p class="eyebrow">(.*?)</p>'),
        "author_detail": grab(r'<div class="author-info">.*?<span>(.*?)</span>'),
        "body": grab(r"</h1>\s*(.*?)\s*</article>"),
    }


def write_fragment(path: Path, meta: dict, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    header = json.dumps(meta, ensure_ascii=False, indent=2)
    path.write_text(f"<!--site\n{header}\n-->\n{body.strip()}\n", encoding="utf-8", newline="\n")


def _load_fragment(rel: str) -> dict | None:
    path = CONTENT / rel
    if not path.is_file() or path.name.startswith("_"):
        return None
    text = path.read_text(encoding="utf-8")
    if text.startswith("<!--site"):
        end = text.find("-->")
        meta = json.loads(text[len("<!--site"):end])
        body = text[end + 3:].strip()
    else:
        meta, body = {}, text.strip()
    meta["rel"] = rel
    return {"meta": meta, "body": body}


def _pages() -> dict[str, dict]:
    found = {}
    if not CONTENT.is_dir():
        return found
    for path in CONTENT.rglob("*.html"):
        if path.name.startswith("_"):
            continue
        rel = path.relative_to(CONTENT).as_posix()
        page = _load_fragment(rel)
        if page:
            found[rel] = page
    return found


def _esc(value: object) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _prefix(rel: str) -> str:
    depth = rel.count("/")
    return "../" * depth


def _lang_suffix(catalog: dict, lang: str) -> str:
    for item in catalog["languages"]:
        if item["id"] == lang:
            return item["suffix"]
    return ""


def _day_name(day: int, lang: str, catalog: dict) -> str:
    return f"day-{day:02d}{_lang_suffix(catalog, lang)}.html"


def _exists(rel: str) -> bool:
    return (CONTENT / rel).is_file()


def render(rel: str) -> str | None:
    catalog = load_catalog()
    if rel in ("", "index.html"):
        return _shell(catalog)
    if rel == "tools/series.html":
        return _series_summary(rel)
    if rel == "tools/qlu.html":
        return _qlu_summary(rel)
    if rel == "tools/kindle.html":
        return _kindle_reading(rel)
    if rel == "tools/translate.html":
        return _precise_translation(rel)
    series = _series_index(rel, catalog)
    if series:
        return _series(rel, catalog, series)
    page = _load_fragment(rel)
    if page:
        return _reading(page, catalog)
    section = _section_for(rel, catalog)
    if section and section.get("id") == "tools":
        return _tools(rel)
    if section:
        return _hub(rel, catalog, section)
    return None


def build(out: Path) -> int:
    catalog = load_catalog()
    paths = {"index.html"}
    for section in catalog["sections"]:
        start = section["start"]
        if not start.endswith("/"):
            start += "/"
        paths.add(start + "index.html")
        for group in section["groups"]:
            for article in group.get("articles") or []:
                paths.add(article["href"])
    paths.update(_pages())
    if out.exists():
        shutil.rmtree(out)
    count = 0
    for rel in sorted(paths):
        html_text = render(rel)
        if html_text is None:
            continue
        dest = out / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(html_text, encoding="utf-8", newline="\n")
        count += 1
    if STATIC.is_dir():
        for path in STATIC.rglob("*"):
            if not path.is_file():
                continue
            dest = out / path.relative_to(STATIC)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, dest)
    (out / ".nojekyll").write_text("", encoding="utf-8")
    return count


def _series_index(rel: str, catalog: dict) -> dict | None:
    for section in catalog["sections"]:
        for group in section["groups"]:
            series = group.get("series")
            if not series:
                continue
            href = series["href"] if series["href"].endswith("/") else series["href"] + "/"
            if rel == href + "index.html":
                return series
    return None


def _section_for(rel: str, catalog: dict) -> dict | None:
    for section in catalog["sections"]:
        start = section["start"] if section["start"].endswith("/") else section["start"] + "/"
        if rel == start + "index.html":
            return section
    return None


def _shell(catalog: dict) -> str:
    starts = {section["id"]: section["start"] for section in catalog["sections"]}
    menu = []
    navs = []
    for index, section in enumerate(catalog["sections"]):
        current = ' aria-current="page"' if index == 0 else ""
        menu.append(
            f'<a href="#{_esc(section["id"])}" data-section="{_esc(section["id"])}"{current}>{_esc(section["label"])}</a>'
        )
        hidden = "" if index == 0 else " hidden"
        blocks = []
        for author, chunks in _author_chunks(section["groups"]):
            parts = [f'<p class="nav-author">{_esc(author)}</p>']
            for group in chunks:
                if group.get("date"):
                    parts.append(f'<p class="nav-date">{_esc(group["date"])}</p>')
                series = group.get("series")
                articles = group.get("articles") or []
                if series:
                    parts.append(
                        '<button class="nav-series" type="button" aria-expanded="true" '
                        f'aria-controls="{_esc(series["id"])}" data-href="{_esc(series["href"])}">'
                        f'{_esc(series["title"])}</button>'
                    )
                    links = "\n".join(_nav_article(article) for article in articles)
                    parts.append(f'<div class="nav-days is-open" id="{_esc(series["id"])}">\n{links}\n</div>')
                elif articles:
                    parts.extend(_nav_article(article) for article in articles)
                else:
                    parts.append('<p class="nav-empty">Articles will appear here.</p>')
            blocks.append('<div class="nav-group">\n' + "\n".join(parts) + "\n</div>")
        navs.append(
            f'<nav class="shell-nav" data-section="{_esc(section["id"])}" aria-label="Articles by author"{hidden}>\n'
            + "\n".join(blocks)
            + "\n</nav>"
        )
    home = catalog["sections"][0]["start"]
    starts_json = json.dumps(starts, ensure_ascii=False)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{_esc(catalog["title"])}</title>
  <link rel="icon" href="{_esc(catalog["logo"])}">
  <link rel="stylesheet" href="css/site.css">
  <link rel="stylesheet" href="css/shell.css">
</head>
<body class="shell">
  <header class="shell-top">
    <a class="shell-brand" href="#home">
      <img src="{_esc(catalog["logo"])}" alt="">
      <span>{_esc(catalog["brand"])}</span>
    </a>
    <nav class="shell-menu" aria-label="Sections">
      {"".join(menu)}
    </nav>
    <button class="shell-nav-toggle" type="button" aria-expanded="false" aria-controls="shell-body">Articles</button>
  </header>
  <div class="shell-body" id="shell-body">
    {"".join(navs)}
    <div class="shell-read">
      <iframe id="read" name="read" title="Reading" src="{_esc(home)}"></iframe>
    </div>
  </div>
  <script>window.SHELL_SECTIONS = {starts_json};</script>
  <script src="shell.js"></script>
</body>
</html>
"""


def _document(lang: str, title: str, prefix: str, inner: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="{_esc(lang)}">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{_esc(title)}</title>
  <link rel="stylesheet" href="{prefix}css/site.css">
  <link rel="stylesheet" href="{prefix}css/shell.css">
</head>
<body>
  <div class="site-wrap">
    <p class="pssm-back-home"><a href="{prefix or "./"}">Self Knowledge</a></p>
{inner}
  </div>
</body>
</html>
"""


def _by(meta: dict, catalog: dict) -> tuple[dict, dict]:
    block = catalog["chrome"][meta["chrome"]]
    lang = meta.get("lang") or "en"
    voice = dict(block["by"].get(lang) or block["by"]["en"])
    if meta.get("author_detail"):
        voice["author_detail"] = meta["author_detail"]
    return voice, block


def _header(prefix: str, voice: dict, block: dict, links: list[tuple[str, str]]) -> str:
    nav = ""
    if links:
        anchors = "\n        ".join(f'<a href="{_esc(href)}">{_esc(label)}</a>' for href, label in links)
        nav = f"\n      <nav>\n        {anchors}\n      </nav>"
    return f"""    <header class="site-header">
      <a class="site-brand" href="index.html">
        <img src="{prefix}{_esc(block["image"])}" alt="{_esc(block["alt"])}">
        <span class="brand-text">{_esc(voice["series_title"])}
        <span>{_esc(voice["series_by"])}</span></span>
      </a>{nav}
    </header>"""


def _reading(page: dict, catalog: dict) -> str:
    meta = page["meta"]
    voice, block = _by(meta, catalog)
    rel = meta["rel"]
    prefix = _prefix(rel)
    folder = str(Path(rel).parent.as_posix())
    lang = meta.get("lang") or "en"
    links = _lang_links(meta, catalog, folder)
    parts = [_header(prefix, voice, block, links)]
    if meta.get("day"):
        parts.append(_day_strip(meta, catalog, folder))
    eyebrow = f'\n    <p class="eyebrow">{_esc(meta["eyebrow"])}</p>' if meta.get("eyebrow") else ""
    when = f'\n    <p class="reading-date">{_esc(meta["date"])}</p>' if meta.get("date") else ""
    footer = f'\n    <footer class="site-footer">{_esc(voice["footer"])}</footer>' if voice.get("footer") else ""
    parts.append(
        f"""    <article class="post-card">
    <div class="author-row">
      <img src="{prefix}{_esc(block["image"])}" alt="{_esc(block["alt"])}">
      <div class="author-info">
        <strong>{_esc(voice["author_name"])}</strong>
        <span>{_esc(voice["author_detail"])}</span>
      </div>{_reading_lang_nav(meta, catalog, folder)}
    </div>{when}{eyebrow}
    <h1>{_esc(meta["h1"])}</h1>
    {page["body"]}
    </article>"""
    )
    if meta.get("day"):
        parts.append(_pager(meta, catalog, folder))
    if footer:
        parts.append(footer.lstrip("\n"))
    return _document(lang, meta.get("title") or meta["h1"], prefix, "\n".join(parts))


def _reading_lang_nav(meta: dict, catalog: dict, folder: str) -> str:
    """Language switch beside the author name. The pane hides the page header."""
    stem = re.sub(r"-(te|kn)$", "", Path(meta["rel"]).stem)
    current = meta.get("lang") or "en"
    anchors = []
    for item in catalog["languages"]:
        name = f"{stem}{item['suffix']}.html"
        if not _exists(f"{folder}/{name}"):
            continue
        mark = ' aria-current="page"' if item["id"] == current else ""
        anchors.append(f'<a href="{_esc(name)}"{mark}>{_esc(item["label"])}</a>')
    if len(anchors) < 2:
        return ""
    return f"""
      <nav aria-label="Language">
        {"\n        ".join(anchors)}
      </nav>"""


def _lang_links(meta: dict, catalog: dict, folder: str) -> list[tuple[str, str]]:
    voice, _block = _by(meta, catalog)
    links = []
    if voice.get("programme"):
        links.append(("index.html", voice["programme"]))
    day = meta.get("day")
    if not day:
        return links
    lang = meta.get("lang") or "en"
    wanted = []
    if lang == "te":
        wanted = ["en"]
    elif lang == "kn":
        wanted = ["en", "te"]
    labels = {item["id"]: item["label"] for item in catalog["languages"]}
    for other in wanted:
        name = _day_name(int(day), other, catalog)
        if _exists(f"{folder}/{name}"):
            links.append((name, labels[other]))
    return links


def _days(catalog: dict, chrome_id: str) -> int:
    block = catalog["chrome"].get(chrome_id) or {}
    try:
        count = int(block.get("days") or 9)
    except (TypeError, ValueError):
        count = 9
    return count if count > 0 else 9


def _day_file(folder: str, day: int, lang: str, catalog: dict) -> str:
    name = _day_name(day, lang, catalog)
    if _exists(f"{folder}/{name}"):
        return name
    english = _day_name(day, "en", catalog)
    if lang != "en" and _exists(f"{folder}/{english}"):
        return english
    return ""


def _day_strip(meta: dict, catalog: dict, folder: str) -> str:
    lang = meta.get("lang") or "en"
    current = int(meta["day"])
    links = []
    for day in range(1, _days(catalog, meta.get("chrome") or "") + 1):
        name = _day_file(folder, day, lang, catalog)
        if not name:
            links.append(f"<span>{day}</span>")
            continue
        mark = ' class="is-current"' if day == current else ""
        links.append(f'<a href="{_esc(name)}"{mark}>{day}</a>')
    return f'    <nav class="day-strip" aria-label="Days">\n      ' + "\n      ".join(links) + "\n    </nav>"


def _pager(meta: dict, catalog: dict, folder: str) -> str:
    voice, _block = _by(meta, catalog)
    lang = meta.get("lang") or "en"
    day = int(meta["day"])
    word = voice.get("day") or "Day"
    if day <= 1:
        previous = f'<span>{_esc(voice.get("prev_first") or "← Previous")}</span>'
    else:
        name = _day_file(folder, day - 1, lang, catalog)
        if name:
            previous = f'<a href="{_esc(name)}">← {_esc(word)} {day - 1}</a>'
        else:
            previous = f'<a href="index.html">← {_esc(voice.get("programme") or "Programme")}</a>'
    last = _days(catalog, meta.get("chrome") or "")
    nxt_name = "" if day >= last else _day_file(folder, day + 1, lang, catalog)
    if not nxt_name:
        nxt = f'<a href="index.html">{_esc(voice.get("programme") or "Programme")} →</a>'
    else:
        nxt = f'<a href="{_esc(nxt_name)}">{_esc(word)} {day + 1} →</a>'
    return f'    <nav class="pager">\n      {previous}\n      {nxt}\n    </nav>'


def _series(rel: str, catalog: dict, series: dict) -> str:
    block = catalog["chrome"][series["chrome"]]
    voice = block["by"]["en"]
    prefix = _prefix(rel)
    intro_path = CONTENT / block["intro"]
    intro = intro_path.read_text(encoding="utf-8").strip() if intro_path.is_file() else ""
    folder = str(Path(rel).parent.as_posix())
    items = []
    for day in range(1, _days(catalog, series["chrome"]) + 1):
        english = _day_name(day, "en", catalog)
        page = _load_fragment(f"{folder}/{english}")
        if not page:
            items.append(
                f"""        <li>
          <div class="day-item">
            <span class="day-main"><strong>{_esc(voice["day"])} {day}</strong></span>
            <div class="day-langs"><span class="pending">Coming soon</span></div>
          </div>
        </li>"""
            )
            continue
        subtitle = page["meta"]["h1"]
        langs = []
        for item in catalog["languages"]:
            name = _day_name(day, item["id"], catalog)
            if _exists(f"{folder}/{name}"):
                langs.append(f'<a href="{_esc(name)}">{_esc(item["label"])}</a>')
        items.append(
            f"""        <li>
          <div class="day-item">
            <a class="day-main" href="{_esc(english)}">
              <strong>{_esc(voice["day"])} {day}</strong>
              <em>{_esc(subtitle)}</em>
            </a>
            <div class="day-langs">
              {"".join(langs)}
            </div>
          </div>
        </li>"""
        )
    youtube = ""
    if block.get("youtube"):
        youtube = (
            f'<br>\n    <a href="{_esc(block["youtube"])}" target="_blank" rel="noopener">'
            f'{_esc(block.get("youtube_label") or block["youtube"])}</a>'
        )
    inner = f"""{_header(prefix, voice, block, [("index.html", voice["programme"])])}
    <div class="hub-card">
      <h1>{_esc(block["h1"])}</h1>
      {intro}
      <p class="week-label">{_esc(block["week_label"])}</p>
      <ul class="day-list">
{chr(10).join(items)}
      </ul>
    </div>
    <footer class="site-footer">{_esc(voice["footer"])}{youtube}</footer>"""
    return _document("en", block.get("index_title") or voice["series_title"], prefix, inner)


def _tools(rel: str) -> str:
    prefix = _prefix(rel)
    inner = f"""    <div class="hub-card tool-card">
      <h1>Format / Beautify a reading</h1>
      <p class="lede">Format keeps every word. Beautify shapes a Kindle reading or blurb. Check languages to download.</p>
      <form class="tool-form" id="beautify">
        <div class="tool-grid">
          <div class="tool-field tool-field--file">
            <label for="captions-file">Captions (.txt)</label>
            <input id="captions-file" name="captions" type="file" accept=".txt,text/plain">
          </div>
          <div class="tool-field tool-field--speaker">
            <label for="speaker-only">Speaker only <span class="tool-hint">optional</span></label>
            <input id="speaker-only" name="speaker" type="text" placeholder="e.g. Dr. Lakshmi Newton">
          </div>
          <fieldset class="tool-field tool-langs">
            <legend>Languages <span class="tool-hint">Beautify</span></legend>
            <div class="tool-checks">
              <label class="tool-check" for="lang-original">
                <input id="lang-original" name="lang" type="checkbox" value="original" checked>
                <span>Original</span>
              </label>
              <label class="tool-check" for="lang-en">
                <input id="lang-en" name="lang" type="checkbox" value="en">
                <span>English</span>
              </label>
              <label class="tool-check" for="lang-hi">
                <input id="lang-hi" name="lang" type="checkbox" value="hi">
                <span>Hindi</span>
              </label>
            </div>
          </fieldset>
          <div class="tool-field tool-field--options">
            <label class="tool-check" for="blurb-content">
              <input id="blurb-content" name="blurb" type="checkbox">
              <span>Blurb</span>
            </label>
          </div>
          <div class="tool-field tool-field--actions">
            <div class="tool-actions tool-actions--prepare">
              <button type="button" class="tool-secondary" id="format-btn">Format the reading</button>
              <button type="button" id="beautify-btn">Beautify</button>
            </div>
            <p class="tool-status" id="tool-status" role="status"></p>
          </div>
        </div>
      </form>
    </div>
    <script src="{prefix}tools.js"></script>"""
    return _document("en", "Tools · Self Knowledge", prefix, inner)


def _series_summary(rel: str) -> str:
    prefix = _prefix(rel)
    inner = f"""    <div class="hub-card tool-card">
      <h1>Series summary</h1>
      <p class="lede">Add class transcripts one by one, or drop the whole set. Each session is rephrased into a reading that keeps the original context. Length follows the session.</p>
      <form class="tool-form" id="series">
        <div class="tool-grid">
          <div class="tool-drop" id="series-drop">
            <p>Drop .txt transcripts here, or add them one by one.</p>
            <label class="tool-file-btn" for="series-files">Add transcripts</label>
            <input id="series-files" type="file" accept=".txt,.md,text/plain,text/markdown" multiple hidden>
          </div>
          <ul class="tool-files" id="series-list"></ul>
          <div class="tool-field">
            <label for="series-title">Series title <span class="tool-hint">optional</span></label>
            <input id="series-title" name="title" type="text" placeholder="e.g. Patriji Jnana Saaram">
          </div>
          <div class="tool-field">
            <label for="series-lang">Language</label>
            <select id="series-lang" name="lang">
              <option value="original" selected>Original</option>
              <option value="en">English</option>
              <option value="hi">Hindi</option>
            </select>
          </div>
          <div class="tool-field tool-field--actions">
            <div class="tool-actions tool-actions--prepare">
              <button type="button" id="series-btn" disabled>Summarize</button>
              <button type="button" class="tool-secondary" id="series-clear">Clear list</button>
            </div>
            <p class="tool-status" id="series-status" role="status"></p>
          </div>
        </div>
      </form>
    </div>
    <script src="{prefix}series.js"></script>"""
    return _document("en", "Series summary · Self Knowledge", prefix, inner)


def _qlu_summary(rel: str) -> str:
    prefix = _prefix(rel)
    inner = f"""    <div class="hub-card tool-card">
      <h1>QLU summary</h1>
      <p class="lede">Quantum Life University. Add class transcripts one by one, or drop the whole set. The card stays within 75 words. The Read more covers every teaching and stays between 1200 and 1500 words.</p>
      <form class="tool-form" id="series" data-note-api="/api/qlu-note" data-summary-api="/api/qlu" data-file-stem="qlu-card-and-read-more">
        <div class="tool-grid">
          <div class="tool-drop" id="series-drop">
            <p>Drop .txt transcripts here, or add them one by one.</p>
            <label class="tool-file-btn" for="series-files">Add transcripts</label>
            <input id="series-files" type="file" accept=".txt,.md,text/plain,text/markdown" multiple hidden>
          </div>
          <ul class="tool-files" id="series-list"></ul>
          <div class="tool-field">
            <label for="series-title">Title <span class="tool-hint">optional</span></label>
            <input id="series-title" name="title" type="text" placeholder="e.g. Patriji Jnana Saaram">
          </div>
          <div class="tool-field">
            <label for="series-lang">Language</label>
            <select id="series-lang" name="lang">
              <option value="original" selected>Original</option>
              <option value="en">English</option>
              <option value="hi">Hindi</option>
            </select>
          </div>
          <div class="tool-field tool-field--actions">
            <div class="tool-actions tool-actions--prepare">
              <button type="button" id="series-btn" disabled>Summarize</button>
              <button type="button" class="tool-secondary" id="series-clear">Clear list</button>
            </div>
            <p class="tool-status" id="series-status" role="status"></p>
          </div>
        </div>
      </form>
    </div>
    <script src="{prefix}series.js"></script>"""
    return _document("en", "QLU summary · Self Knowledge", prefix, inner)


def _kindle_reading(rel: str) -> str:
    prefix = _prefix(rel)
    inner = f"""    <div class="hub-card tool-card">
      <h1>Kindle reading</h1>
      <p class="lede">Upload an HTML reading. The wording is rephrased, with a heading for each teaching. Every concept from the original stays. Choose English or Hindi only when you want a translation.</p>
      <form class="tool-form" id="kindle">
        <div class="tool-grid">
          <div class="tool-field tool-field--file">
            <label for="kindle-file">HTML reading</label>
            <input id="kindle-file" name="html" type="file" accept=".html,.htm,text/html">
          </div>
          <div class="tool-field">
            <label for="kindle-title">Title <span class="tool-hint">optional</span></label>
            <input id="kindle-title" name="title" type="text" placeholder="e.g. Morning class">
          </div>
          <div class="tool-field">
            <label for="kindle-lang">Language</label>
            <select id="kindle-lang" name="lang">
              <option value="original" selected>Original</option>
              <option value="en">English</option>
              <option value="hi">Hindi</option>
            </select>
          </div>
          <div class="tool-field tool-field--actions">
            <div class="tool-actions tool-actions--prepare">
              <button type="button" id="kindle-btn">Shape the reading</button>
            </div>
            <p class="tool-status" id="kindle-status" role="status"></p>
          </div>
        </div>
      </form>
    </div>
    <script src="{prefix}kindle.js"></script>"""
    return _document("en", "Kindle reading · Self Knowledge", prefix, inner)


def _precise_translation(rel: str) -> str:
    prefix = _prefix(rel)
    inner = f"""    <div class="hub-card tool-card">
      <h1>Precise translation</h1>
      <p class="lede">Upload an HTML reading in its original language, or a Kindle reading. The download keeps the same headings, paragraphs, and lists, and translates each sentence to match that context. Choose English, Hindi, or Telugu.</p>
      <form class="tool-form" id="translate">
        <div class="tool-grid">
          <div class="tool-field tool-field--file">
            <label for="translate-file">HTML reading</label>
            <input id="translate-file" name="html" type="file" accept=".html,.htm,text/html">
          </div>
          <div class="tool-field">
            <label for="translate-title">Title <span class="tool-hint">optional</span></label>
            <input id="translate-title" name="title" type="text" placeholder="e.g. Morning class">
          </div>
          <div class="tool-field">
            <label for="translate-lang">Language</label>
            <select id="translate-lang" name="lang">
              <option value="en" selected>English</option>
              <option value="hi">Hindi</option>
              <option value="te">Telugu</option>
            </select>
          </div>
          <div class="tool-field tool-field--actions">
            <div class="tool-actions tool-actions--prepare">
              <button type="button" id="translate-btn">Translate</button>
            </div>
            <p class="tool-status" id="translate-status" role="status"></p>
          </div>
        </div>
      </form>
    </div>
    <script src="{prefix}translate.js"></script>"""
    return _document("en", "Precise translation · Self Knowledge", prefix, inner)


def _nav_article(article: dict) -> str:
    also = article.get("also") or []
    extra = f' data-also="{_esc(" ".join(also))}"' if also else ""
    return (
        f'<a class="nav-article" href="{_esc(article["href"])}"{extra}>'
        f'{_esc(article["label"])}</a>'
    )


def _article_href(from_rel: str, href: str) -> str:
    return Path(os.path.relpath(href, Path(from_rel).parent)).as_posix()


def _author_chunks(groups: list[dict]) -> list[tuple[str, list[dict]]]:
    """Keep site.json date groups, but show each author once in menus/hubs."""
    chunks: list[tuple[str, list[dict]]] = []
    for group in groups:
        author = group.get("author") or ""
        if chunks and chunks[-1][0] == author:
            chunks[-1][1].append(group)
        else:
            chunks.append((author, [group]))
    return chunks


def _hub(rel: str, catalog: dict, section: dict) -> str:
    prefix = _prefix(rel)
    groups = []
    for author, author_groups in _author_chunks(section["groups"]):
        blocks = [f"      <h2>{_esc(author)}</h2>"]
        for group in author_groups:
            if group.get("date"):
                blocks.append(f'      <p class="reading-date">{_esc(group["date"])}</p>')
            articles = group.get("articles") or []
            if articles:
                blocks.extend(
                    f'      <p><a href="{_esc(_article_href(rel, article["href"]))}">{_esc(article["label"])}</a></p>'
                    for article in articles
                )
            else:
                blocks.append('      <p class="nav-empty">Articles will appear here.</p>')
        groups.append(
            f"""    <section class="reading-group">
{chr(10).join(blocks)}
    </section>"""
        )
    listing = "\n".join(groups)
    inner = f"""    <div class="hub-card">
      <h1>{_esc(section.get("hub_title") or section["label"])}</h1>
      <p class="lede">{_esc(section.get("hub_lede") or "")}</p>
      {listing}
    </div>"""
    title = f'{section.get("hub_title") or section["label"]} · Self Knowledge'
    return _document("en", title, prefix, inner)


def published_paths() -> list[str]:
    catalog = load_catalog()
    paths = ["index.html"]
    for section in catalog["sections"]:
        start = section["start"] if section["start"].endswith("/") else section["start"] + "/"
        paths.append(start + "index.html")
    paths.extend(_pages())
    return paths
