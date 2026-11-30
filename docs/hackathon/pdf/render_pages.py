"""Render every page of a PDF to PNG for visual inspection (uses pypdfium2, already installed locally).

  python docs/hackathon/pdf/render_pages.py artifacts/submission/KAIRA_Project_Description_Submission.pdf <out_dir> [scale]
"""
import sys
from pathlib import Path

import pypdfium2 as pdfium

src, out = Path(sys.argv[1]), Path(sys.argv[2])
scale = float(sys.argv[3]) if len(sys.argv) > 3 else 1.5
out.mkdir(parents=True, exist_ok=True)
pdf = pdfium.PdfDocument(str(src))
print(f"{len(pdf)} pages")
for i in range(len(pdf)):
    img = pdf[i].render(scale=scale).to_pil()
    img.save(out / f"page_{i + 1:02d}.png")
