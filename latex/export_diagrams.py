"""Convert vector SVG diagrams in ../diagrams/ into borderless vector PDFs in latex/image/."""

from __future__ import annotations

from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent.parent
DIAGRAMS_DIR = ROOT / "diagrams"
OUT_DIR = ROOT / "latex" / "image"
EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")

SVGS = [
    "burndown_chart.svg",
    "sequence_diagram.svg",
    "state_diagram.svg",
    "class_diagram.svg",
    "architecture_diagram.svg",
]


def export_svg_to_pdf(svg_path: Path, pdf_path: Path) -> None:
    svg_text = svg_path.read_text(encoding="utf-8")
    m = re.search(r'viewBox="0 0 (\d+(?:\.\d+)?) (\d+(?:\.\d+)?)"', svg_text)
    w, h = (float(m.group(1)), float(m.group(2))) if m else (800.0, 450.0)

    html = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8" />
<style>
  @page {{ size: {w}px {h}px; margin: 0; }}
  html, body {{ margin: 0; padding: 0; width: {w}px; height: {h}px; overflow: hidden; }}
  svg {{ display: block; width: {w}px; height: {h}px; }}
</style>
</head>
<body>{svg_text}</body>
</html>"""

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        html_file = tmp_path / "diagram.html"
        html_file.write_text(html, encoding="utf-8")
        profile = tmp_path / "profile"
        cmd = [
            str(EDGE),
            "--headless=new",
            "--no-sandbox",
            "--disable-gpu",
            "--disable-extensions",
            "--no-first-run",
            "--no-pdf-header-footer",
            f"--user-data-dir={profile}",
            f"--print-to-pdf={pdf_path}",
            html_file.resolve().as_uri(),
        ]
        subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=30)
    print(f"Exported {pdf_path.name} ({pdf_path.stat().st_size:,} bytes)")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name in SVGS:
        svg_path = DIAGRAMS_DIR / name
        pdf_path = OUT_DIR / f"{svg_path.stem}.pdf"
        export_svg_to_pdf(svg_path, pdf_path)


if __name__ == "__main__":
    main()
