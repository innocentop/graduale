#!/usr/bin/env python3
"""
Generate the Graduale Novum O.P. website.

    python3 generate.py PATH/TO/graduale-tex/build  [--out _site] [--previews]

Reads masses.json from the build folder that tools/build_graduale.py writes in
graduale-tex, and writes a complete static site to _site/:

    _site/index.html              the Temporale, season by season
    _site/mass/<slug>.html        one page per Mass, with every chant
    _site/chants.html             every chant, A–Z and by genre
    _site/search-index.js         what the search box in the header looks through
    _site/masses/  chants/  zips/ the PDFs, GABC scores and zips, copied from build/
    _site/style.css

Every link is relative, so the site works at innocentop.github.io/graduale/ or on
its own domain. A Mass whose PDF has not been built yet is still listed, without
download buttons.

--previews also draws each chant in notation as a sharp PNG shown on its Mass page
(needs pdftoppm and Pillow: `brew install poppler` and `pip3 install pillow`).

Standard library only (Python 3.8+).
"""

import argparse
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATES = os.path.join(HERE, "templates")

SITE_TITLE = "Graduale Novum Ordinis Prædicatorum"
INTRO = (
    "The <em>Graduale Novum Ordinis Prædicatorum</em> provides the chants of the Mass according to "
    "the <em>Ordo Cantus Missae</em> with melodies drawn from the musical tradition of the Order of "
    "Preachers. The chants are edited from three exemplar manuscripts of the Dominican liturgy "
    "compiled in the 13th century by Humbert of Romans. This is a work in progress, and feedback is "
    "welcome (<a href=\"mailto:innocent.smith@nd.edu\">innocent.smith@nd.edu</a>)"
)
EDITOR = "Edited by fr. Innocent Smith, O.P."

e = html.escape
VERSION = ""   # set in main(): changes whenever the styles or the chants change, so browsers fetch fresh copies


def icon_download():
    return ('<svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" '
            'stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
            '<path d="M12 4v11M7 10l5 5 5-5M5 20h14"/></svg>')


def lines_html(text):
    """Plain text with ℣./℟. lines -> HTML paragraphs."""
    return "".join("<p>%s</p>" % e(l) for l in text.split("\n") if l.strip())


def translation_lines(text):
    """The English translations put ℣. inline; break before each one to match the Latin."""
    return text.replace(" ℣. ", "\n℣. ").replace(" ℟. ", "\n℟. ")


def aligned_texts(latin, english):
    """Latin and English side by side, paragraph by paragraph: each Latin paragraph shares a row
    with its English one, so verses and doxology line up. On a narrow screen the CSS order puts
    all the Latin first, then all the English."""
    la = [l for l in latin.split("\n") if l.strip()]
    en = [l for l in english.split("\n") if l.strip()]
    n = max(len(la), len(en))
    cells = []
    for i in range(n):
        cells.append('<p class="la" style="--o:%d">%s</p>' % (i, e(la[i]) if i < len(la) else ""))
        cells.append('<p class="en%s" style="--o:%d">%s</p>'
                     % (" first" if i == 0 else "", 100 + i, e(en[i]) if i < len(en) else ""))
    return '<div class="texts">%s</div>' % "".join(cells)


NAV = [("temporale", "index.html", "Temporale"), ("index", "chants.html", "Index of Chants")]


def page(title, body, root, description="", current=""):
    with open(os.path.join(TEMPLATES, "page.html"), encoding="utf-8") as f:
        tpl = f.read()
    nav = "".join('<a href="%s%s"%s>%s</a>' % (root, href, ' aria-current="page"' if key == current else "", label)
                  for key, href, label in NAV)
    return (tpl.replace("{{title}}", e(title))
               .replace("{{nav}}", nav)
               .replace("{{version}}", VERSION)
               .replace("{{description}}", e(description or SITE_TITLE))
               .replace("{{root}}", root)
               .replace("{{site_title}}", e(SITE_TITLE))
               .replace("{{editor}}", e(EDITOR))
               .replace("{{body}}", body))


def exists(build, rel):
    return bool(rel) and os.path.exists(os.path.join(build, rel))


def copy_tree(build, out, sub):
    src = os.path.join(build, sub)
    if not os.path.isdir(src):
        return 0
    n = 0
    for dirpath, _, files in os.walk(src):
        rel = os.path.relpath(dirpath, build)
        for f in files:
            if f.endswith((".pdf", ".gabc", ".zip", ".png")):
                os.makedirs(os.path.join(out, rel), exist_ok=True)
                shutil.copy2(os.path.join(dirpath, f), os.path.join(out, rel, f))
                n += 1
    return n


PREVIEW_DPI = 300          # 4.5in of staff -> about 1350px wide: sharp on high-resolution screens
STAFF_FILL = 0.6           # a row this full of ink (across the music) is a staff line


def _norm(w):
    return "".join(ch for ch in unicodedata.normalize("NFKD", w.lower()) if ch.isalnum())


def _pdf_words(pdf_abs):
    """[(page_index, word, yMin, yMax)] in points, from pdftotext -bbox."""
    r = subprocess.run(["pdftotext", "-bbox", pdf_abs, "-"], stdout=subprocess.PIPE,
                       stderr=subprocess.DEVNULL, text=True, errors="replace")
    out, page = [], -1
    for line in r.stdout.splitlines():
        if "<page " in line:
            page += 1
        m = re.search(r'yMin="([\d.]+)" xMax="[\d.]+" yMax="([\d.]+)">([^<]*)</word>', line)
        if m:
            out.append((page, html.unescape(m.group(3)), float(m.group(1)), float(m.group(2))))
    return out


def _find_seq(words, seq, start=0):
    """Index in words of the first run matching the normalised words of seq."""
    seq = [w for w in (_norm(x) for x in seq) if w]
    if not seq:
        return None
    norm = [_norm(w[1]) for w in words]
    for i in range(start, len(norm) - len(seq) + 1):
        if norm[i:i + len(seq)] == seq:
            return i
    return None


def make_preview(pdf_abs, png_abs, part="", translation=""):
    """The whole chant as one sharp PNG: every page of its PDF, without the heading above the
    score or the English translation below it (both are shown as text on the page).
    The heading and the translation are found from the PDF's own text positions."""
    from PIL import Image
    if os.path.exists(png_abs) and os.path.getmtime(png_abs) >= os.path.getmtime(pdf_abs):
        return True
    scale = PREVIEW_DPI / 72.0
    words = _pdf_words(pdf_abs)

    head_cut = None                      # (page, y in points) just below the heading
    if part:
        i = _find_seq(words[:12], part.split()[:2])
        if i is not None:
            head_cut = (words[i][0], words[i][3] + 1.5)
    tail_cut = None                      # (page, y in points) just above the translation
    if translation:
        first = re.sub(r"[℣℟]\.?", " ", translation).split()[:5]
        i = _find_seq(words, first)
        if i is not None:
            tail_cut = (words[i][0], words[i][2] - 1.5)

    tmp = png_abs[:-4] + "-page"
    r = subprocess.run(["pdftoppm", "-r", str(PREVIEW_DPI), "-gray", "-png", pdf_abs, tmp],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    folder = os.path.dirname(png_abs)
    pages = sorted(f for f in os.listdir(folder) if f.startswith(os.path.basename(tmp)) and f.endswith(".png"))
    try:
        if r.returncode != 0 or not pages:
            return False
        parts = []
        for n, f in enumerate(pages):
            if tail_cut and n > tail_cut[0]:
                break
            im = Image.open(os.path.join(folder, f)).convert("L")
            top, bottom = 0, im.height
            if head_cut and n == head_cut[0]:
                top = int(head_cut[1] * scale)
            if tail_cut and n == tail_cut[0]:
                bottom = int(tail_cut[1] * scale)
            if bottom - top < 10:
                continue
            region = im.crop((0, top, im.width, bottom))
            box = region.point(lambda v: 255 if v < 160 else 0).getbbox()
            if box:
                parts.append(region.crop(box))
        if not parts:
            return False
        pad, gap = 24, 48
        w = max(p.width for p in parts) + 2 * pad
        h = sum(p.height for p in parts) + gap * (len(parts) - 1) + 2 * pad
        out = Image.new("L", (w, h), 255)
        y = pad
        for p in parts:
            out.paste(p, (pad, y))
            y += p.height + gap
        out = out.quantize(colors=16)      # grey-scale engraving: 16 shades keep it smooth and small
        out.save(png_abs, optimize=True)
        return True
    finally:
        for f in pages:
            try:
                os.remove(os.path.join(folder, f))
            except OSError:
                pass


# ---------------------------------------------------------------- melody for the Play button

_STEPS = [0, 2, 4, 5, 7, 9, 11]          # C D E F G A B
BASE_UNIT = 1.0
MALE_CENTRE, MALE_TOP, MALE_BOTTOM = 57, 62, 43    # A3; D4; G2 (MIDI numbers)
BAR_RESTS = {",": 0.5, "`": 0.25, ";": 1.0, ":": 1.5, "::": 2.5}


def _final_clivis(g):
    """True when the last neume of a group's notes (after the last / ! or space) is a clivis:
    two notes, the second lower."""
    g = re.sub(r"\[[^\]]*\]", "", g.split("|")[0])
    seg = re.split(r"[/! ]+", g.strip())[-1] if g.strip() else ""
    pitches = [c.lower() for k, c in enumerate(seg)
               if "a" <= c.lower() <= "m" and not (k + 1 < len(seg) and seg[k + 1] in "xXyY#+")
               and not (k > 0 and seg[k - 1] in "cf" and c.isdigit())]
    return len(pitches) == 2 and pitches[1] < pitches[0]


def gabc_melody(text):
    """The notes of a GABC score as [[midi, beats], ...] (midi None = rest), for simple playback.
    Equal note values; a dot (mora) or a horizontal episema doubles a note; the note before a bar is
    doubled, and so is the first note of a clivis there; a pitch repeated within
    one syllable (distropha, tristropha, repeated punctum) is held as one note; bars become rests;
    clefs (c1–c4, f1–f4, cb…) and flats (x, X) / naturals (y, Y) are followed; custodes are skipped."""
    lines = text.splitlines()
    for i, l in enumerate(lines):
        if l.strip() == "%%":
            lines = lines[i + 1:]
            break
    body = "\n".join(l.split("%")[0] for l in lines)
    notes = []
    clef_pos, clef_deg, clef_flat = 9, 0, False   # default c4: do on the 4th line (j)
    flats = set()

    last = {"text": "", "start": 0}               # the last group that had notes, for bar lengthening

    def lengthen_before_bar(group_text, start):
        """Mora vocis: the note before a bar is doubled (unless already long); if the
        last neume is a clivis, its first note is doubled as well."""
        if not notes or notes[-1][0] is None or notes[-1][0] == "|":
            return
        notes[-1][1] = max(notes[-1][1], 2 * BASE_UNIT)
        if _final_clivis(group_text) and len(notes) - start >= 2 and notes[-2][0] is not None:
            notes[-2][1] = max(notes[-2][1], 2 * BASE_UNIT)

    def rest(beats):
        if notes and notes[-1][0] is None:
            notes[-1][1] = max(notes[-1][1], beats)
        elif notes:
            notes.append([None, beats])

    # text before each group tells us where words end (a space before the next syllable)
    for m in re.finditer(r"([^()]*)\(([^()]*)\)", body):
        before, g = m.group(1), m.group(2)
        if re.search(r"\s$", before) or before.strip() == "":
            if re.search(r"\S", before) or re.search(r"\s", before):
                flats.clear()                                  # new word: accidentals lapse
        group_start = len(notes)
        g = g.split("|")[0]                                    # drop nabc
        g = re.sub(r"\[[^\]]*\]", "", g)                     # drop [attributes]
        g = g.replace("{", "").replace("}", "")
        i = 0
        while i < len(g):
            ch = g[i]
            cm = re.match(r"(c|f)(b?)([1-4])", g[i:])
            if cm and (i == 0 or not g[i - 1].isalpha()):
                clef_pos = 3 + 2 * (int(cm.group(3)) - 1)
                clef_deg = 0 if cm.group(1) == "c" else 3
                clef_flat = bool(cm.group(2))
                flats.clear()
                i += cm.end()
                continue
            if g.startswith("::", i) or ch in ",;:":
                if len(notes) > group_start:          # bar inside a group with notes
                    lengthen_before_bar(g[:i], group_start)
                else:
                    lengthen_before_bar(last["text"], last["start"])
            if g.startswith("::", i):
                rest(BAR_RESTS["::"]); flats.clear(); i += 2; continue
            if ch in ",`":                               # quarter bar / virgula: no silence, just a soft break
                if notes and notes[-1][0] is not None:
                    notes.append(["|", 0])
                flats.clear(); i += 1
                while i < len(g) and (g[i].isdigit() or g[i] in "?'_"):
                    i += 1
                continue
            if ch in ";:":
                rest(BAR_RESTS[ch]); flats.clear(); i += 1
                while i < len(g) and (g[i].isdigit() or g[i] in "?'_"):
                    i += 1
                continue
            low = ch.lower()
            if "a" <= low <= "m":
                pos = ord(low) - ord("a")
                j = i + 1
                if j < len(g) and g[j] in "xXyY#":           # an alteration, not a note
                    if g[j] in "xX":
                        flats.add(pos)
                    else:
                        flats.discard(pos)
                    i = j + 1
                    while i < len(g) and g[i] in "#?":
                        i += 1
                    continue
                if j < len(g) and g[j] == "+":               # custos
                    i = j + 1
                    continue
                deg = pos - clef_pos + clef_deg
                octave, step = divmod(deg, 7)
                midi = 60 + 12 * octave + _STEPS[step]
                if step == 6 and (pos in flats or clef_flat):
                    midi -= 1
                beats = BASE_UNIT
                while j < len(g) and g[j] in "vVsoOwr~<>=-'q_.0123456789":
                    if g[j] == ".":
                        beats = 2 * BASE_UNIT
                    elif g[j] == "_":
                        beats = 2 * BASE_UNIT          # horizontal episema: doubled, like a dot
                    j += 1
                if notes and notes[-1][0] == midi and len(notes) > group_start:
                    notes[-1][1] += beats          # same pitch again within the syllable: hold it
                else:
                    notes.append([midi, beats])
                i = j
                continue
            i += 1
        if len(notes) > group_start and notes[-1][0] is not None:
            last["text"], last["start"] = g, group_start
    while notes and notes[-1][0] in (None, "|"):
        notes.pop()
    if not notes:
        return []
    # move into a comfortable range for men's voices: the middle of the melody near the A below
    # middle C, keeping the highest note no higher than the D above middle C where possible
    pitches = sorted(n[0] for n in notes if isinstance(n[0], int))
    shift = MALE_CENTRE - pitches[len(pitches) // 2]
    if pitches[-1] + shift > MALE_TOP:
        shift = max(MALE_TOP - pitches[-1], MALE_BOTTOM - pitches[0])
    return [[(n[0] + shift) if isinstance(n[0], int) else n[0], n[1]] for n in notes]


def melody_attr(gabc_abs):
    try:
        with open(gabc_abs, encoding="utf-8") as f:
            mel = gabc_melody(f.read())
    except OSError:
        return ""
    if sum(1 for m, d in mel if isinstance(m, int)) < 2:
        return ""
    return " ".join("|" if m == "|" else ("r" if m is None else str(m)) + ("" if d == 1 else ":%g" % d) for m, d in mel)


# ---------------------------------------------------------------- pages

def index_page(data, build):
    seasons = data["seasons"]
    tabs, panels = [], []
    for i, s in enumerate(seasons):
        sel = "true" if i == 0 else "false"
        tabs.append('<a class="tab" role="tab" id="tab-%s" href="#%s" aria-controls="%s" aria-selected="%s">%s</a>'
                    % (s["id"], s["id"], s["id"], sel, e(s["label"])))
        rows = []
        for m in s["masses"]:
            introit = next((c["incipit"] for c in m["chants"] if c.get("part") in ("Officium", "Introitus", "Introit")), "")
            has_pdf = exists(build, m["pdf"])
            btn = ('<a class="btn ghost red" href="%s" aria-label="Download PDF: %s">%s PDF</a>'
                   % (e(m["pdf"]), e(m["title"]), icon_download())) if has_pdf else '<span class="soon">PDF to come</span>'
            rows.append(
                '<li class="row"><div class="row-main"><a class="row-title" href="mass/%s.html">%s</a>'
                '<span class="incipit">%s</span></div>'
                '<span class="count">%d chants</span><div class="row-btns">%s'
                '<a class="btn ghost" href="mass/%s.html">Chants</a></div></li>'
                % (m["slug"], e(m["title"]), e(introit), len(m["chants"]), btn, m["slug"]))
        panels.append('<section class="panel" role="tabpanel" id="%s" aria-labelledby="tab-%s">'
                      '<h3 class="season-name">%s</h3><ul class="rows">%s</ul></section>'
                      % (s["id"], s["id"], e(s["label"]), "".join(rows)))
    n_m = sum(len(s["masses"]) for s in seasons)
    n_c = sum(len(m["chants"]) for s in seasons for m in s["masses"])
    body = """
<section class="hero wrap">
  <h1>Graduale Novum<br>Ordinis Prædicatorum</h1>
  <p class="intro">%s</p>
  <p class="editor">%s</p>
</section>
<section class="wrap temporale">
  <div class="section-head"><h2>Proprium de Tempore</h2><p>%d Masses · %d chants</p></div>
  <nav class="tabs" role="tablist" aria-label="Liturgical seasons">%s</nav>
  %s
</section>
""" % (INTRO, e(EDITOR), n_m, n_c, "".join(tabs), "".join(panels))
    return page(SITE_TITLE, body, "", "Proper chants of the Mass according to the Dominican tradition, with PDFs and GABC scores.",
                "temporale")


def player_html(mel, label, key):
    """Play button with its own pitch (kept for this chant alone) and speed (shared by every chant)."""
    return (
        '<div class="player" role="group" aria-label="Play %s" data-key="%s">'
        '<button type="button" class="btn ghost play" data-melody="%s" aria-label="Play %s">'
        '<svg class="i-play" aria-hidden="true" width="14" height="14" viewBox="0 0 24 24"><path d="M7 4l13 8-13 8z" fill="currentColor"/></svg>'
        '<svg class="i-stop" aria-hidden="true" width="14" height="14" viewBox="0 0 24 24"><rect x="6" y="6" width="12" height="12" fill="currentColor"/></svg>'
        '<span>Play</span></button>'
        '<span class="ctl"><span class="ctl-label">Pitch</span>'
        '<button type="button" class="step" data-pitch="-1" aria-label="Lower by a semitone">−</button>'
        '<output class="pitch-value" aria-live="polite">0</output>'
        '<button type="button" class="step" data-pitch="1" aria-label="Higher by a semitone">+</button></span>'
        '<span class="ctl"><span class="ctl-label">Speed</span>'
        '<button type="button" class="step" data-speed-step="-1" aria-label="Slower">−</button>'
        '<output class="speed-value" aria-live="polite">Normal</output>'
        '<button type="button" class="step" data-speed-step="1" aria-label="Faster">+</button></span>'
        '<span class="notes" aria-live="polite">Starts on <b class="note-first"></b> · Final <b class="note-final"></b>'
        ' (Range: <b class="note-low"></b>–<b class="note-high"></b>)</span>'
        '</div>') % (label, e(key), mel, label)


def mass_page(m, season, prev_m, next_m, build, previews):
    has_pdf, has_zip = exists(build, m["pdf"]), exists(build, m.get("zip", ""))
    dl = []
    if has_pdf:
        dl.append('<a class="btn red big" href="../%s">%s Download the full Mass (PDF)</a>' % (e(m["pdf"]), icon_download()))
    if has_zip:
        dl.append('<a class="btn ghost big" href="../%s">All chants as PDF and GABC (.zip)</a>' % e(m["zip"]))
    if not dl:
        dl.append('<p class="soon">The PDF of this Mass is still to come.</p>')

    cards, group = [], None
    for c in m["chants"]:
        if c.get("group") and c["group"] != group:
            group = c["group"]
            cards.append('<h3 class="group">%s</h3>' % e(group))
        btns = []
        if exists(build, c.get("pdf")):
            btns.append('<a class="btn red" href="../%s" aria-label="PDF: %s %s">%s PDF</a>'
                        % (e(c["pdf"]), e(c.get("part", "")), e(c.get("incipit", "")), icon_download()))
        mel = melody_attr(os.path.join(build, c["gabc"])) if exists(build, c.get("gabc")) else ""
        player = player_html(mel, e(c.get("part", "") + " " + c.get("incipit", "")), c.get("source") or c["gabc"]) if mel else ""
        if exists(build, c.get("gabc")):
            btns.append('<a class="btn ghost" href="../%s" download>GABC</a>' % e(c["gabc"]))
        meta = " · ".join(x for x in ["Mode " + c["mode"] if c.get("mode") else "", c.get("reference", "")] if x)
        preview = ""
        png = c.get("pdf", "")[:-4] + ".png" if c.get("pdf") else ""
        if previews and png and os.path.exists(os.path.join(previews, png)):
            preview = ('<a class="preview" href="../%s"><img src="../%s" alt="%s %s in Gregorian notation" loading="lazy"></a>'
                       % (e(c["pdf"]), e(png), e(c.get("part", "")), e(c.get("incipit", ""))))
        texts = ""
        if c.get("latin") or c.get("translation"):
            texts = aligned_texts(c.get("latin", ""), translation_lines(c.get("translation", "")))
        cards.append("""
<article class="chant" id="%s">
  <div class="chant-head">
    <div>
      <p class="part">%s</p>
      %s
      <h4>%s</h4>
      <p class="meta">%s</p>
    </div>
    <div class="chant-btns">%s</div>
  </div>
  %s%s%s
</article>""" % (chant_id(c), e(c.get("part", "")),
                 '<p class="rubric">%s</p>' % e(c["rubric"]) if c.get("rubric") else "",
                 e(c.get("incipit", "")), e(meta), "".join(btns), preview, player, texts))

    nav = '<nav class="neighbours" aria-label="Neighbouring Masses">%s%s</nav>' % (
        '<a href="%s.html">‹ %s</a>' % (prev_m["slug"], e(prev_m["title"])) if prev_m else "<span></span>",
        '<a href="%s.html">%s ›</a>' % (next_m["slug"], e(next_m["title"])) if next_m else "<span></span>")
    body = """
<div class="wrap">
  <nav class="crumbs" aria-label="Breadcrumb"><a href="../index.html">Temporale</a><span aria-hidden="true">›</span><a href="../index.html#%s">%s</a><span aria-hidden="true">›</span><span>%s</span></nav>
  <section class="mass-head">
    <div><h1>%s</h1><p class="sub">%d chants</p></div>
    <div class="mass-dl">%s</div>
  </section>
  %s
  %s
  %s
</div>""" % (season["id"], e(season["label"]), e(m["title"]), e(m["title"]), len(m["chants"]),
             "".join(dl), "", "".join(cards), nav)
    return page(m["title"] + " — " + SITE_TITLE, body, "../", "", "temporale")


# ---------------------------------------------------------------- index of chants and search

GENRES = [   # file prefix, name of one, heading for all
    ("in", "Officium", "Officia"),
    ("gr", "Responsorium", "Responsoria"),
    ("al", "Alleluia", "Alleluia"),
    ("tr", "Tractus", "Tractus"),
    ("se", "Sequentia", "Sequentiæ"),
    ("of", "Offertorium", "Offertoria"),
    ("co", "Communio", "Communiones"),
    ("an", "Antiphona", "Antiphonæ"),
    ("hy", "Hymnus", "Hymni"),
]
OTHER = ("other", "", "Alii cantus")


def chant_id(c):
    return "c-" + os.path.splitext(os.path.basename(c.get("pdf") or c.get("gabc") or "chant"))[0]


def genre_of(c):
    prefix = os.path.basename(c.get("source") or c.get("gabc") or "").split("--")[0]
    for g in GENRES:
        if g[0] == prefix:
            return g
    return OTHER


def sort_key(text):
    t = text.replace("Æ", "Ae").replace("æ", "ae").replace("Œ", "Oe").replace("œ", "oe")
    t = "".join(ch for ch in unicodedata.normalize("NFD", t) if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", t.lower())).strip()


def chant_entries(data):
    """One entry per chant (by its GABC source), with every Mass that uses it."""
    entries = {}
    for s in data["seasons"]:
        for m in s["masses"]:
            for c in m["chants"]:
                key = c.get("source") or c.get("gabc") or (m["slug"] + c.get("incipit", ""))
                g = genre_of(c)
                ent = entries.setdefault(key, {"incipit": "", "genre": g, "label": g[1] or c.get("part", ""),
                                               "mode": c.get("mode", ""), "uses": []})
                if len(c.get("incipit", "")) > len(ent["incipit"]):
                    ent["incipit"] = c.get("incipit", "")
                ent["uses"].append((m, "mass/%s.html#%s" % (m["slug"], chant_id(c))))
    out = list(entries.values())
    out.sort(key=lambda x: (sort_key(x["incipit"]), x["label"]))
    return out


def index_row(ent, show_genre=True):
    meta = " · ".join(x for x in [ent["label"] if show_genre else "", "Mode " + ent["mode"] if ent["mode"] else ""] if x)
    where = " · ".join('<a href="%s">%s</a>' % (e(u), e(m["title"])) for m, u in ent["uses"])
    return ('<li><a class="idx-title" href="%s">%s</a><span class="idx-genre">%s</span>'
            '<span class="idx-where">%s</span></li>' % (e(ent["uses"][0][1]), e(ent["incipit"]), e(meta), where))


def chants_page(data):
    ents = chant_entries(data)
    letters, alpha, cur = [], [], None
    for ent in ents:
        L = (sort_key(ent["incipit"])[:1] or "#").upper()
        if L != cur:
            if cur is not None:
                alpha.append("</ul>")
            cur = L
            letters.append('<a href="#L-%s">%s</a>' % (L, L))
            alpha.append('<h3 class="letter" id="L-%s">%s</h3><ul class="idx">' % (L, L))
        alpha.append(index_row(ent))
    if cur is not None:
        alpha.append("</ul>")

    jump, by_genre = [], []
    for g in GENRES + [OTHER]:
        mine = [x for x in ents if x["genre"] == g]
        if not mine:
            continue
        jump.append('<a href="#g-%s">%s</a>' % (g[0], e(g[2])))
        by_genre.append('<h3 class="letter" id="g-%s">%s <span class="idx-count">%d</span></h3><ul class="idx">%s</ul>'
                        % (g[0], e(g[2]), len(mine), "".join(index_row(x, False) for x in mine)))

    body = """
<div class="wrap">
  <section class="mass-head"><div><h1>Index of Chants</h1><p class="sub">%d chants</p></div></section>
  <nav class="tabs" role="tablist" aria-label="Arrangement">
    <a class="tab" role="tab" id="tab-alphabetical" href="#alphabetical" aria-controls="alphabetical" aria-selected="true">Alphabetical</a>
    <a class="tab" role="tab" id="tab-by-genre" href="#by-genre" aria-controls="by-genre" aria-selected="false">By genre</a>
  </nav>
  <section class="panel" role="tabpanel" id="alphabetical" aria-labelledby="tab-alphabetical">
    <h2 class="season-name">Alphabetical</h2>
    <nav class="jump" aria-label="Letters">%s</nav>
    %s
  </section>
  <section class="panel" role="tabpanel" id="by-genre" aria-labelledby="tab-by-genre">
    <h2 class="season-name">By genre</h2>
    <nav class="jump" aria-label="Genres">%s</nav>
    %s
  </section>
</div>""" % (len(ents), "".join(letters), "".join(alpha), "".join(jump), "".join(by_genre))
    return page("Index of Chants — " + SITE_TITLE, body, "", "Every chant of the Graduale Novum O.P., alphabetically and by genre.",
                "index")


def search_index(data):
    items = []
    for s in data["seasons"]:
        for m in s["masses"]:
            items.append([m["title"], s["label"], "mass/%s.html" % m["slug"], sort_key(m["title"] + " " + s["label"])])
    for s in data["seasons"]:
        for m in s["masses"]:
            for c in m["chants"]:
                hay = " ".join([c.get("incipit", ""), c.get("part", ""), genre_of(c)[1], c.get("reference", ""),
                                c.get("latin", ""), c.get("translation", ""), m["title"]])
                items.append([c.get("incipit", ""), "%s · %s" % (c.get("part", ""), m["title"]),
                              "mass/%s.html#%s" % (m["slug"], chant_id(c)), sort_key(hay)])
    return "window.GRADUALE_SEARCH=" + json.dumps(items, ensure_ascii=False, separators=(",", ":")) + ";\n"


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("build", help="the build folder in graduale-tex (holds masses.json)")
    ap.add_argument("--out", default=os.path.join(HERE, "_site"))
    ap.add_argument("--previews", action="store_true", help="draw score previews (needs pdftoppm)")
    a = ap.parse_args()

    build = os.path.abspath(a.build)
    with open(os.path.join(build, "masses.json"), encoding="utf-8") as f:
        data = json.load(f)
    global VERSION
    h = hashlib.sha1()
    for path in (os.path.join(TEMPLATES, "style.css"), os.path.join(build, "masses.json")):
        with open(path, "rb") as f:
            h.update(f.read())
    VERSION = h.hexdigest()[:8]
    out = os.path.abspath(a.out)
    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(os.path.join(out, "mass"))

    copied = sum(copy_tree(build, out, d) for d in ("masses", "chants", "zips"))

    previews = None
    if a.previews:
        try:
            import PIL  # noqa: F401
            have_pil = True
        except ImportError:
            have_pil = False
        if not shutil.which("pdftoppm") or not have_pil:
            print("Previews need pdftoppm and Pillow (brew install poppler; pip3 install pillow): skipping them")
        else:
            previews = out
            cache = os.path.join(HERE, ".preview-cache")     # kept between runs (git-ignored)
            drawn = reused = 0
            for s in data["seasons"]:
                for m in s["masses"]:
                    for c in m["chants"]:
                        if not exists(build, c.get("pdf")):
                            continue
                        png_rel = c["pdf"][:-4] + ".png"
                        cached = os.path.join(cache, png_rel)
                        key = hashlib.sha1((c.get("part", "") + "\n" + c.get("translation", "")).encode("utf-8")).hexdigest()
                        key_file = cached + ".key"
                        old_key = open(key_file).read() if os.path.exists(key_file) else ""
                        if old_key != key and os.path.exists(cached):
                            os.remove(cached)            # heading or translation changed: redraw
                        os.makedirs(os.path.dirname(cached), exist_ok=True)
                        fresh = os.path.exists(cached)
                        if make_preview(os.path.join(build, c["pdf"]), cached, c.get("part", ""), c.get("translation", "")):
                            with open(key_file, "w") as f:
                                f.write(key)
                            if fresh and os.path.getmtime(cached) >= os.path.getmtime(os.path.join(build, c["pdf"])):
                                reused += 1
                            else:
                                drawn += 1
                            os.makedirs(os.path.dirname(os.path.join(out, png_rel)), exist_ok=True)
                            shutil.copy2(cached, os.path.join(out, png_rel))
            print("Previews: %d drawn, %d reused" % (drawn, reused))

    shutil.copy2(os.path.join(TEMPLATES, "style.css"), os.path.join(out, "style.css"))
    shutil.copy2(os.path.join(TEMPLATES, "op-shield.png"), os.path.join(out, "op-shield.png"))
    with open(os.path.join(out, ".nojekyll"), "w") as f:
        f.write("")

    with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as f:
        f.write(index_page(data, build))
    with open(os.path.join(out, "chants.html"), "w", encoding="utf-8") as f:
        f.write(chants_page(data))
    with open(os.path.join(out, "search-index.js"), "w", encoding="utf-8") as f:
        f.write(search_index(data))
    flat = [(m, s) for s in data["seasons"] for m in s["masses"]]
    for i, (m, s) in enumerate(flat):
        prev_m = flat[i - 1][0] if i > 0 else None
        next_m = flat[i + 1][0] if i + 1 < len(flat) else None
        with open(os.path.join(out, "mass", m["slug"] + ".html"), "w", encoding="utf-8") as f:
            f.write(mass_page(m, s, prev_m, next_m, build, previews))

    print("Wrote %s: %d Mass pages, %d files copied" % (os.path.relpath(out), len(flat), copied))


if __name__ == "__main__":
    sys.exit(main())
