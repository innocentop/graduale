#!/usr/bin/env python3
"""
Generate the Graduale Novum O.P. website.

    python3 generate.py PATH/TO/graduale-tex/build  [--out _site] [--previews]

Reads masses.json from the build folder that tools/build_graduale.py writes in
graduale-tex, and writes a complete static site to _site/:

    _site/index.html              the Temporale, season by season
    _site/mass/<slug>.html        one page per Mass, with every chant
    _site/masses/  chants/  zips/ the PDFs, GABC scores and zips, copied from build/
    _site/style.css

Every link is relative, so the site works at innocentop.github.io/graduale/ or on
its own domain. A Mass whose PDF has not been built yet is still listed, without
download buttons.

--previews also draws a picture of the opening of each chant (needs pdftoppm,
from poppler: `brew install poppler`).

Standard library only (Python 3.8+).
"""

import argparse
import html
import json
import os
import shutil
import subprocess
import sys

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


def page(title, body, root, description=""):
    with open(os.path.join(TEMPLATES, "page.html"), encoding="utf-8") as f:
        tpl = f.read()
    return (tpl.replace("{{title}}", e(title))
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


def make_preview(pdf_abs, png_abs):
    """Top of the first page of a chant PDF, as a PNG."""
    if os.path.exists(png_abs) and os.path.getmtime(png_abs) >= os.path.getmtime(pdf_abs):
        return True
    base = png_abs[:-4]
    r = subprocess.run(["pdftoppm", "-png", "-r", "150", "-f", "1", "-l", "1", "-singlefile",
                        "-x", "55", "-y", "68", "-W", "720", "-H", "340", pdf_abs, base],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return r.returncode == 0 and os.path.exists(png_abs)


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
    return page(SITE_TITLE, body, "", "Proper chants of the Mass according to the Dominican tradition, with PDFs and GABC scores.")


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
        if exists(build, c.get("gabc")):
            btns.append('<a class="btn ghost" href="../%s" download>GABC</a>' % e(c["gabc"]))
        meta = " · ".join(x for x in ["Mode " + c["mode"] if c.get("mode") else "", c.get("reference", "")] if x)
        preview = ""
        png = c.get("pdf", "")[:-4] + ".png" if c.get("pdf") else ""
        if previews and png and os.path.exists(os.path.join(previews, png)):
            preview = ('<a class="preview" href="../%s"><img src="../%s" alt="Opening of %s %s in Gregorian notation" loading="lazy"></a>'
                       % (e(c["pdf"]), e(png), e(c.get("part", "")), e(c.get("incipit", ""))))
        texts = ""
        if c.get("latin") or c.get("translation"):
            texts = ('<div class="texts"><div class="latin" lang="la">%s</div><div class="english">%s</div></div>'
                     % (lines_html(c.get("latin", "")), lines_html(translation_lines(c.get("translation", "")))))
        cards.append("""
<article class="chant">
  <div class="chant-head">
    <div>
      <p class="part">%s</p>
      %s
      <h4>%s</h4>
      <p class="meta">%s</p>
    </div>
    <div class="chant-btns">%s</div>
  </div>
  %s%s
</article>""" % (e(c.get("part", "")),
                 '<p class="rubric">%s</p>' % e(c["rubric"]) if c.get("rubric") else "",
                 e(c.get("incipit", "")), e(meta), "".join(btns), preview, texts))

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
</div>""" % (season["id"], e(season["label"]), e(m["title"]), e(m["title"]), len(m["chants"]),
             "".join(dl), "".join(cards), nav)
    return page(m["title"] + " — " + SITE_TITLE, body, "../")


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
    out = os.path.abspath(a.out)
    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(os.path.join(out, "mass"))

    copied = sum(copy_tree(build, out, d) for d in ("masses", "chants", "zips"))

    previews = None
    if a.previews:
        if not shutil.which("pdftoppm"):
            print("pdftoppm not found: skipping previews (brew install poppler)")
        else:
            previews = out
            for s in data["seasons"]:
                for m in s["masses"]:
                    for c in m["chants"]:
                        if exists(out, c.get("pdf")):
                            make_preview(os.path.join(out, c["pdf"]), os.path.join(out, c["pdf"][:-4] + ".png"))

    shutil.copy2(os.path.join(TEMPLATES, "style.css"), os.path.join(out, "style.css"))
    shutil.copy2(os.path.join(TEMPLATES, "op-shield.png"), os.path.join(out, "op-shield.png"))
    with open(os.path.join(out, ".nojekyll"), "w") as f:
        f.write("")

    with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as f:
        f.write(index_page(data, build))
    flat = [(m, s) for s in data["seasons"] for m in s["masses"]]
    for i, (m, s) in enumerate(flat):
        prev_m = flat[i - 1][0] if i > 0 else None
        next_m = flat[i + 1][0] if i + 1 < len(flat) else None
        with open(os.path.join(out, "mass", m["slug"] + ".html"), "w", encoding="utf-8") as f:
            f.write(mass_page(m, s, prev_m, next_m, build, previews))

    print("Wrote %s: %d Mass pages, %d files copied" % (os.path.relpath(out), len(flat), copied))


if __name__ == "__main__":
    sys.exit(main())
