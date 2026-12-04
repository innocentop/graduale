# Graduale Novum Ordinis Prædicatorum — website

The website for the *Graduale Novum O.P.*: the chants of the Mass according to the *Ordo Cantus Missae*, with melodies from the tradition of the Order of Preachers, edited by fr. Innocent Smith, O.P.

The chants themselves live in the `atelier` repository (`graduale-tex`). This repository only turns them into a website.

## How it fits together

```
atelier/graduale-tex                       this repository
  *.tex, graduale-chants/*.gabc
  tools/build_graduale.py  ──►  build/  ──►  generate.py  ──►  _site/  ──►  gh-pages branch  ──►  GitHub Pages
                                 masses.json
                                 masses/*.pdf
                                 chants/<mass>/*.pdf, *.gabc
                                 zips/*.zip
```

- **`main`** holds the code: `generate.py`, `publish.sh` and `templates/`.
- **`gh-pages`** holds the published site, PDFs included. `publish.sh` replaces it with a single fresh commit each time, so old PDFs do not pile up in the history.

## Publishing a new revision

1. Build the PDFs in `graduale-tex` (only what changed is recompiled):

   ```bash
   cd ~/Documents/GitHub/atelier/graduale-tex
   python3 tools/build_graduale.py
   ```

2. Publish:

   ```bash
   cd ~/Documents/GitHub/graduale
   ./publish.sh ~/Documents/GitHub/atelier/graduale-tex/build
   ```

   Add `--previews` to show each chant in notation on its Mass page, as a sharp image of the whole chant (needs `pdftoppm` and Pillow: `brew install poppler` and `pip3 install pillow`). The pictures are kept in `.preview-cache/`, so later publishes only redraw chants whose PDF or text changed.

To look at the site before publishing, run `python3 generate.py <build folder>` and open `_site/index.html`.

## One-time setup

In the repository's **Settings › Pages**, set *Source* to **Deploy from a branch**, branch **gh-pages**, folder **/ (root)**. The site then appears at <https://innocentop.github.io/graduale/>.

## Requirements

Python 3.8 or later (standard library only) and `git`. Building the PDFs needs LuaLaTeX with Gregorio 6.1 or later, as for compiling the Graduale by hand.
