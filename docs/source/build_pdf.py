"""Builds SafeSide-overview.pdf from pdf.template.html with headless Chromium.
usage: python build_pdf.py <frontend/node_modules/@fontsource> <out.pdf>"""
import pathlib, sys
from playwright.sync_api import sync_playwright
from build import render, here

fs, out = sys.argv[1], pathlib.Path(sys.argv[2])
src = here / "_pdf.html"
src.write_text(render("pdf.template.html", ("result", "library", "mresult")), encoding="utf-8")
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page()
    pg.goto(src.as_uri()); pg.wait_for_timeout(800)
    pg.pdf(path=str(out), print_background=True, prefer_css_page_size=True, display_header_footer=True,
           header_template="<span></span>",
           footer_template='<div style="font-size:7px;color:#9a8a6e;width:100%;text-align:center;letter-spacing:1px">SAFESIDE  ·  <span class="pageNumber"></span> / <span class="totalPages"></span></div>')
    b.close()
src.unlink()
