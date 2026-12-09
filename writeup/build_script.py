"""Video script as .txt and .pdf. Edit video_script.txt, then run this to rebuild the PDF."""
import html
from pathlib import Path
import pymupdf

HERE = Path(__file__).parent
txt = (HERE / "video_script.txt").read_text()
parts = []
for block in txt.strip().split("\n\n"):
    lines = block.strip().split("\n")
    if lines[0].startswith("VIDEO SCRIPT"):
        parts.append(f"<h1>{html.escape(lines[0])}</h1>" + "".join(f"<p class='note'>{html.escape(l)}</p>" for l in lines[1:]))
    elif lines[0].startswith("SLIDE"):
        parts.append(f"<h2>{html.escape(lines[0])}</h2>" + "".join(f"<p>{html.escape(l)}</p>" for l in lines[1:]))
    else:
        parts.append("".join(f"<p class='note'>{html.escape(l)}</p>" for l in lines))
css = """* { font-family: sans-serif; } h1 { font-size: 18pt; margin: 0 0 6pt 0; }
h2 { font-size: 13pt; margin: 16pt 0 4pt 0; color: #2a62c9; }
p { font-size: 14pt; line-height: 1.55; margin: 0 0 4pt 0; } .note { font-size: 11pt; color: #555; }"""
story = pymupdf.Story("".join(parts), user_css=css)
writer = pymupdf.DocumentWriter(str(HERE / "video_script.pdf"))
more = True
while more:
    dev = writer.begin_page(pymupdf.paper_rect("a4"))
    more, _ = story.place(pymupdf.paper_rect("a4") + (56, 56, -56, -56))
    story.draw(dev)
    writer.end_page()
writer.close()
print("wrote video_script.pdf")
