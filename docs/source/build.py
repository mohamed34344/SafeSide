"""Builds the self-contained landing page (fonts + screenshots embedded as base64).
usage: python build.py <frontend/node_modules/@fontsource>"""
import base64, pathlib, sys
here = pathlib.Path(__file__).parent
fs = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else None
b64 = lambda p: base64.b64encode(p.read_bytes()).decode()
FONTS = {"AMIRI400": "amiri/files/amiri-arabic-400-normal.woff2", "AMIRI700": "amiri/files/amiri-arabic-700-normal.woff2",
         "ALEX300": "alexandria/files/alexandria-arabic-300-normal.woff2", "ALEX400": "alexandria/files/alexandria-arabic-400-normal.woff2",
         "ALEX600": "alexandria/files/alexandria-arabic-600-normal.woff2"}
def render(template: str, images) -> str:
    t = (here / template).read_text(encoding="utf-8")
    for k, f in FONTS.items():
        t = t.replace("{{%s}}" % k, b64(fs / f))
    for k in images:
        t = t.replace("{{IMG_%s}}" % k, b64(here / f"{k}.jpg"))
    assert "{{" not in t, "unfilled placeholder"
    return t
if __name__ == "__main__":
    out = render("landing.template.html", ("result", "library", "complaints"))
    (here / "SafeSide-landing.html").write_text(out, encoding="utf-8")
    print(len(out) // 1024, "KB")
