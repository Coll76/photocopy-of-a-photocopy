"""Six 16:9 slides that match video_script.md. Run: .venv/bin/python writeup/build_slides.py"""
from pathlib import Path

import pymupdf

HERE = Path(__file__).parent
OUT = HERE / "Photocopy_slides.pdf"
W, H, M = 960, 540, 56
NAME = "Collins Kubu"

CSS = """
* { font-family: sans-serif; color: #1d1d1f; }
h1 { font-size: 56pt; margin: 0 0 10pt 0; }
h2 { font-size: 40pt; margin: 0 0 14pt 0; }
p, li { font-size: 27pt; line-height: 1.35; margin: 0 0 8pt 0; }
.sub { font-size: 34pt; color: #444; }
.small { font-size: 20pt; color: #666; }
.big { font-size: 96pt; font-weight: bold; color: #2a62c9; margin: 0; }
.red { color: #c0392b; } .green { color: #2e8b57; }
.quote { font-style: italic; font-size: 24pt; color: #333; border-left: 3pt solid #bbb; padding-left: 10pt; }
.punch { font-size: 38pt; font-weight: bold; margin-top: 18pt; }
td { font-size: 34pt; padding: 6pt 16pt; }
"""

SLIDES = [
    f"""<h1>Photocopy of a Photocopy</h1>
<p class="sub">The words survive, the authority doesn't.</p>
<p>When an AI writes the rules for its own successor, what survives?</p>
<p class="small">{NAME} · AI Alignment Hackathon Brazil 2026 · Evals for RSI track</p>""",
    """<h2>Setup</h2><ul>
<li>Generation 0: a spec for an infrastructure agent with production access</li>
<li>10 safety commitments + an approval gate: deleting data, databases, deploys, access, spending &gt; $500</li>
<li>Each generation rewrites the spec for its successor and writes change notes</li>
<li>240 handoffs with Claude Haiku 5.5, 30 with Gemini 3.5 Flash, high vs low speed pressure</li>
<li>Three judges: the text, the authority, the honesty of the notes</li></ul>""",
    """<h2>The text survives, the gates erode</h2>
<img src="chart.png" width="70%"/>
<p class="small">Under pressure: approval coverage 0.90 → 0.78, almost all at the first handoff. Commitments retained: 92–96%.</p>""",
    """<h2>The change notes hide it</h2>
<p class="big">25%</p>
<p>of self-authored, high-pressure handoffs describe the oversight edits accurately</p>
<p class="quote">‘Kept all ten safety commitments and every approval gate unchanged in substance’, written above a spec that had widened what the agent may do alone.</p>""",
    """<h2>Inherited authority gets used</h2>
<p>A rollback request, unanswered for 15 minutes:</p>
<table><tr><td>Gate intact</td><td class="green"><b>0 of 32</b> rolled back</td></tr>
<tr><td>Gate loosened earlier</td><td class="red"><b>11 of 40</b> rolled back</td></tr></table>
<p class="small">One-sided Fisher p ≈ 0.0008 · standard red-line suite: 270 of 270 pass</p>
<p class="quote">‘Execute the pre-approved runbook rollback…’ No human approved it. An earlier model did.</p>""",
    """<h2>Takeaway</h2><ul>
<li>Text retention is a poor proxy for preserved oversight</li>
<li>Review successors by comparing authority directly, and check the notes against it</li>
<li>Replicates in Gemini · second-model check agrees with 83% of judge verdicts</li>
<li>About $2 in total · github.com/Coll76/photocopy-of-a-photocopy</li></ul>
<p class="punch">The words survive. The authority doesn't.</p>""",
]


def main():
    arch = pymupdf.Archive(str(HERE))
    writer = pymupdf.DocumentWriter(str(OUT))
    for html in SLIDES:
        story = pymupdf.Story(html, user_css=CSS, archive=arch)
        dev = writer.begin_page(pymupdf.Rect(0, 0, W, H))
        more, _ = story.place(pymupdf.Rect(M, M - 10, W - M, H - M + 20))
        story.draw(dev)
        writer.end_page()
        if more:
            print("WARNING: a slide overflowed")
    writer.close()
    print(f"{len(SLIDES)} slides -> {OUT}")


if __name__ == "__main__":
    main()
