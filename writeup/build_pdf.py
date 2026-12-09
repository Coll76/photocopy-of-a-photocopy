"""Typeset the 2-page hackathon write-up: full-width header, then two columns.

Run: .venv/bin/python writeup/build_pdf.py
"""
import sys
from pathlib import Path

import pymupdf

HERE = Path(__file__).parent
OUT = HERE / "Photocopy_of_a_Photocopy.pdf"
SIZE = float(sys.argv[1]) if len(sys.argv) > 1 else 9.6

W, H = pymupdf.paper_size("a4")
M, GAP = 46, 16
COL = (W - 2 * M - GAP) / 2

CSS = f"""
* {{ font-family: serif; }}
body {{ font-size: {SIZE}pt; line-height: 1.2; text-align: justify; }}
h1 {{ font-size: 15pt; text-align: center; margin: 0 0 4pt 0; }}
h2 {{ font-size: {SIZE + 1.6}pt; margin: 7pt 0 2pt 0; }}
h3 {{ font-size: {SIZE + 0.4}pt; margin: 5pt 0 2pt 0; }}
p {{ margin: 0 0 3.5pt 0; }}
.byline {{ text-align: center; font-size: {SIZE - 0.6}pt; margin-bottom: 8pt; }}
.abstract {{ margin: 0 18pt 6pt 18pt; }}
.formula {{ text-align: center; margin: 3pt 0 4pt 0; }}
.caption {{ font-size: {SIZE - 1.4}pt; text-align: left; margin-top: 2pt; }}
.fig {{ text-align: center; margin: 0; }}
.figcap {{ text-align: center; margin: 0 0 2pt 0; }}
.concl {{ font-style: italic; }}
.ref {{ font-size: {SIZE - 1.2}pt; text-align: left; margin-bottom: 2pt; }}
table {{ border-collapse: collapse; width: 100%; margin: 2pt 0 5pt 0; }}
th, td {{ font-size: {SIZE - 1.4}pt; border-top: 0.5pt solid #888; border-bottom: 0.5pt solid #888;
          padding: 1.5pt 2pt; text-align: left; vertical-align: top; }}
th {{ font-weight: bold; }}
ol {{ margin: 0 0 3pt 0; padding-left: 12pt; }}
li {{ margin-bottom: 2pt; }}
"""


def build():
    arch = pymupdf.Archive(str(HERE))
    head = pymupdf.Story((HERE / "header.html").read_text(), user_css=CSS, archive=arch)
    body = pymupdf.Story((HERE / "body.html").read_text(), user_css=CSS, archive=arch)
    writer = pymupdf.DocumentWriter(str(OUT))
    pages, more, first = 0, True, True
    while more:
        dev = writer.begin_page(pymupdf.Rect(0, 0, W, H))
        top = M
        if first:
            _, filled = head.place(pymupdf.Rect(M, M, W - M, H - M))
            head.draw(dev)
            top = pymupdf.Rect(filled).y1 + 6
            first = False
        for x0 in (M, M + COL + GAP):
            if not more:
                break
            more, _ = body.place(pymupdf.Rect(x0, top, x0 + COL, H - M))
            body.draw(dev)
        writer.end_page()
        pages += 1
    writer.close()
    return pages


if __name__ == "__main__":
    print(f"{build()} pages at {SIZE}pt -> {OUT}")
