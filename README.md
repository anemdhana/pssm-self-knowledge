# pssm-self-knowledge

Local welcome page for Pyramid Spiritual Societies Movement self-knowledge work.

Pages use the parchment stylesheet from the [9-Day Anapanasati programme](https://anemdhana.github.io/awakening-the-wisdom-within/Session-Schedules/9-Day-Anapanasati-Meditation-Spiritual-Seed/index.html). The reading text lives once under `content/`. `pages.py` wraps it in one layout. The Python server renders that locally, and GitHub Actions publishes the same pages.

The first reading series is the 9-day Anapanasati programme from Spiritual Seed (Priyanka), taken from [`awakening-the-wisdom-within-1`](../awakening-the-wisdom-within-1). Rebuild the reading pages with `python scripts/build_anapanasati_series.py`.

Companion to [`pssm-swadhyaya-notes`](../pssm-swadhyaya-notes).

## Start

Python 3.10+ on PATH is enough. No extra packages.

```powershell
cd c:\Users\dhana\GitHub\pssm-self-knowledge
.\start.cmd
```

Opens **http://127.0.0.1:8766/**. Keep the window open. Page edits reload the browser. Ctrl+C stops the server.

```powershell
python serve.py
```

## Tools

The top menu **Tools** page takes a YouTube captions **`.txt`** file. **Format the reading** keeps every original word (punctuation + paragraphs) and downloads one HTML file. **Beautify** shapes a pleasant full reading, or a newsletter blurb that covers the teachings and stays within 450 words. It downloads one HTML file per checked output language: original transcript language (checked by default), English (`…-en.html`), and/or Hindi (`…-hi.html`). Optional **Speaker only** keeps one speaker from multi-speaker captions. Use `scripts/article_reading.py --fragment` later if you want a site fragment under `content/readings/`.

**Series summary** (Tools menu) takes a list of class transcripts. Add them one by one, or drop the whole set. It writes one card (at most 75 words) and one Read more block. The Read more covers every teaching and stays within 450 words. Each class is stated once. It downloads both HTML and Markdown.

**QLU summary** (Tools menu) is the Quantum Life University newsletter path. Same drop-in list of transcripts. The card stays within 75 words. The Read more covers every teaching and stays close to 500 words (450–500). It downloads both HTML and Markdown.

Put a free key from [Google AI Studio](https://aistudio.google.com/apikey) in `.env` as `GEMINI_API_KEY`. The CLI still works:

```powershell
python scripts/beautify_reading.py captions.txt --mode format
python scripts/beautify_reading.py captions.txt --mode beautify
python scripts/beautify_reading.py captions.txt --mode beautify --lang en
python scripts/beautify_reading.py captions.txt --mode beautify --lang hi
python scripts/beautify_reading.py captions.txt --mode beautify --blurb
python scripts/series_summary.py class-01.txt class-02.txt --title "Series title"
python scripts/qlu_summary.py class-01.txt class-02.txt --title "QLU series"
python scripts/news_reading.py reading.md --title "News title"
python scripts/beautify_news.py captions.txt --title "News title"
python scripts/testimonial_teaser.py testimonials.docx -o teaser.txt
python scripts/testimonial_section.py testimonials.docx -o section.txt
python scripts/visit_reading.py village.txt hall.txt -o travelogue.txt
python scripts/visit_reading.py visit.txt --date "15 నవంబర్ 2026" --place "కొత్తపల్లి" --who "డా. న్యూటన్ కొండవీటి గారు" -o visit.txt
```

**News reading** takes a Markdown transcript, not HTML. It writes who is speaking what: a short lead, then one turn per speaker. A name is used only when the transcript gives it. The download is Markdown and HTML.

**Visit reading** is the founders' travelogue. Pass the journey files in date order. It writes a Telugu cover summary of at most 80 words, then one short chapter per journey: date, place, who travelled, what unfolded, and what a reader can carry. The article stays within 3,000 words. The wording stays spiritual, and English phrases become Telugu words. `--date`, `--place`, and `--who` are optional and follow the same file order.

**Testimonial teaser** reads a `.txt` or `.docx` of participant sharings and writes one Telugu paragraph. It covers every person in the file, stays within 75 words, and invites the reader to open the full account. **Testimonial section** writes that teaser plus one Telugu card per person, in the experiences shape used on the newsletter: a kicker, the name, a title, a short quote, and a body of 80 to 180 words.

**Beautify news** runs Beautify on a captions `.txt` file, then the news reading on that text. Leave `--speaker` empty so every voice stays. `--mode`, `--blurb`, `--words`, and `--lang` are the Beautify options. `--title` and `-o` name the news files. It writes the Beautify HTML, the news Markdown, and the news HTML.

This step runs on the local server. The published GitHub Pages site does not call the model.

`scripts/article_reading.py` turns an HTML file into an article reading: the title, the date, then the text. The date is taken from a date line, a `<time>` tag, or the title. When the HTML has no date, the date is today. A leading “Newsletter blurb:” or “న్యూస్‌లెటర్ బ్లర్బ్:” is left off the title.

```powershell
python scripts/article_reading.py talk.html
python scripts/article_reading.py talk.html --date 2026-11-24 --author "Dr. Lakshmi Newton"
python scripts/article_reading.py talk.html --fragment --chrome lakshmi -o content/readings/talk.html
```

The first command writes `talk-reading.html` beside the source. The last one writes a site fragment, and the date appears under the speaker’s name.

## GitHub Pages

Pushing `main` runs `.github/workflows/pages.yml`, which builds the same pages with `python scripts/build_site.py`. In the repository settings, set Pages to **GitHub Actions** once. The site is then at `https://anemdhana.github.io/pssm-self-knowledge/`.

## Layout

```text
pssm-self-knowledge/
  site.json          menu, authors, and shared page chrome
  pages.py           one layout for the server and for Pages
  content/           reading text only
  static/            css, shell.js, portraits
  serve.py
  scripts/build_site.py
  scripts/beautify_reading.py
  scripts/series_summary.py
  scripts/article_reading.py
```
