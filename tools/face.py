#!/usr/bin/env python3
"""The README's pictures, rebuilt from the fictional example instance (for engine contributors, not for runs).

  pip install playwright pillow && python3 -m playwright install chromium
  python3 tools/face.py [--out docs/img] [--chromium PATH]

Renders, with examples/instance as the instance and nothing else, in the engine's default look:
  issue-{phone,desktop}-{light,dark}.png   the edition template's sample pages (site.py template issue):
                                           phone = the cover, story-phone-* = its first story, desktop = cover and story side by side
  widget-<size>.png                        the Home Screen widget in its sizes, from site/widget/preview.json
docs/img/week.svg (the weekly cycle) is drawn by hand and not touched here. Run it again after a template change;
without one the PNGs come out the same (fonts load from Google Fonts, so render online).
"""
import argparse, base64, io, json, os, re, subprocess, sys, tempfile
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
PHONE = {"width": 390, "height": 844}
DESKTOP = {"width": 1280, "height": 800}


def png(raw):
    """Palette PNG: a fraction of the size, the same pixels for the same input."""
    from PIL import Image
    out = io.BytesIO()
    Image.open(io.BytesIO(raw)).convert("RGBA").quantize(256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE) \
        .save(out, "PNG", optimize=True)
    return out.getvalue()


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(ENGINE / "docs" / "img"))
    ap.add_argument("--chromium", help="a Chromium or headless-shell binary instead of Playwright's own")
    a = ap.parse_args()
    try:
        from playwright.sync_api import sync_playwright
        import PIL  # noqa: F401
    except ImportError:
        sys.exit("needs: pip install playwright pillow && python3 -m playwright install chromium")
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "MORNING_FOLD_HOME": str(ENGINE / "examples" / "instance")}
    with tempfile.TemporaryDirectory() as tmp:
        issue = Path(tmp) / "issue.html"
        subprocess.run([sys.executable, str(ENGINE / "tools" / "site.py"), "template", "issue", "--out", str(issue)],
                       env=env, check=True, stdout=subprocess.DEVNULL)
        # the engine's default look, not the example's own theme.css (which stays as the override demo)
        issue.write_text(re.sub(r'<style id="fold-theme">.*?</style>', '<style id="fold-theme"></style>', issue.read_text(), flags=re.S))
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=a.chromium)

            def shoot(name, page, **kw):
                (out / name).write_bytes(png(page.screenshot(animations="disabled", caret="hide", **kw)))
                print(out / name)

            for scheme in ("light", "dark"):
                for kind, size, scale in (("phone", PHONE, 2), ("desktop", DESKTOP, 1)):
                    page = browser.new_page(viewport=size, device_scale_factor=scale, color_scheme=scheme,
                                            reduced_motion="reduce")
                    page.goto(issue.as_uri(), wait_until="networkidle")
                    page.evaluate("document.fonts.ready")
                    shoot(f"issue-{kind}-{scheme}.png", page)
                    if kind == "phone":
                        page.click("#next"); page.wait_for_timeout(200)
                        shoot(f"story-phone-{scheme}.png", page)
                    page.close()
            pics = json.loads((ENGINE / "site" / "widget" / "preview.json").read_text())["pictures"]
            for pic in pics:
                page = browser.new_page(viewport={"width": pic["width"], "height": pic["height"]}, device_scale_factor=2)
                svg = base64.b64decode(pic["src"].split(",", 1)[1]).decode()
                page.set_content(f"<style>*{{margin:0}}svg{{display:block}}</style>{svg}")
                slug = pic["caption"].split(" (")[0].lower().replace(" ", "-")
                shoot(f"widget-{slug}.png", page, omit_background=True)
                page.close()
            browser.close()


if __name__ == "__main__":
    main()
