#!/usr/bin/env python3
"""The README's pictures and the project site (docs/), rebuilt from the fictional example instance (for engine
contributors, not for runs).

  pip install playwright pillow && python3 -m playwright install chromium
  python3 tools/face.py [--chromium PATH] [--film]

Renders, with examples/instance as the instance and nothing else, in the engine's default look:
  docs/img/issue-{phone,desktop}-{light,dark}.png   the edition template's sample pages (site.py template issue):
                                           phone = the cover, story-phone-* = its first story, desktop = cover and story side by side
  docs/img/widget-<size>.png               the Home Screen widget in its sizes, from site/widget/preview.json
  docs/demo/issue.html, docs/demo/week.html   the site's live demo: the issue and week-ahead pages as site.py builds them
  docs/site/page-<n>-<scheme>.webp, week-<scheme>.webp   the demo's pages for the site's phone and week pictures
  docs/widget/widget.js, and site/widget/data.sample.json into docs/index.html's widget-data block: the site draws the
                                           widget with the engine's own code and sample
  docs/demo.mp4, docs/site/poster.jpg      the site's silent film, recorded frame by frame from docs/index.html#film-record
                                           only with --film (needs ffmpeg): one frame in a few runs comes out a pixel
                                           different, so record it again only when the page's night or the demo changed
docs/index.html (the site), docs/brand/ and docs/img/week.svg are written by hand and not touched here. Run it again
after a template change; without one the files come out the same (fonts load from Google Fonts, so render online).
"""
import argparse, base64, io, json, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
DOCS = ENGINE / "docs"
PHONE = {"width": 390, "height": 844}
DESKTOP = {"width": 1280, "height": 800}
FILM = {"width": 1280, "height": 720, "fps": 25, "seconds": 29.6, "poster": 16.0}


def png(raw):
    """Palette PNG: a fraction of the size, the same pixels for the same input."""
    from PIL import Image
    out = io.BytesIO()
    Image.open(io.BytesIO(raw)).convert("RGBA").quantize(256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE) \
        .save(out, "PNG", optimize=True)
    return out.getvalue()


def lossy(raw, kind="WEBP"):
    from PIL import Image
    out = io.BytesIO()
    Image.open(io.BytesIO(raw)).convert("RGB").save(out, kind, quality=82, **({"method": 6} if kind == "WEBP" else {"optimize": True}))
    return out.getvalue()


def page(kind, tmp):
    """site.py's page for the example in the engine's default look (not the example's own theme.css, which stays as
    the override demo), standing alone: an artifact gets its document head from claude.ai, a file on the site doesn't."""
    out = Path(tmp) / f"{kind}.html"
    env = {**os.environ, "MORNING_FOLD_HOME": str(ENGINE / "examples" / "instance")}
    subprocess.run([sys.executable, str(ENGINE / "tools" / "site.py"), "template", kind, "--out", str(out)],
                   env=env, check=True, stdout=subprocess.DEVNULL)
    html = re.sub(r'<style id="fold-theme">.*?</style>', '<style id="fold-theme"></style>', out.read_text(), flags=re.S)
    return ('<!doctype html>\n<html lang="en">\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">\n' + html)


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode())
    print(path)


def opened(browser, path, scheme, **kw):
    page = browser.new_page(color_scheme=scheme, reduced_motion="reduce", **kw)
    page.goto(path.as_uri(), wait_until="networkidle")
    page.evaluate("document.fonts.ready")
    return page


def shot(page, **kw):
    return page.screenshot(animations="disabled", caret="hide", **kw)


def widget_files():
    write(DOCS / "widget" / "widget.js", (ENGINE / "site" / "widget" / "widget.js").read_bytes())
    data = (ENGINE / "site" / "widget" / "data.sample.json").read_text().strip().replace("</", "<\\/")
    index = DOCS / "index.html"
    html, n = re.subn(r'(<script type="application/json" id="widget-data">).*?(</script>)',
                      lambda m: m.group(1) + "\n" + data + "\n" + m.group(2), index.read_text(), count=1, flags=re.S)
    if not n:
        sys.exit("docs/index.html has no widget-data block")
    write(index, html)


def readme_pictures(browser):
    for scheme in ("light", "dark"):
        for kind, size, scale in (("phone", PHONE, 2), ("desktop", DESKTOP, 1)):
            page = opened(browser, DOCS / "demo" / "issue.html", scheme, viewport=size, device_scale_factor=scale)
            write(DOCS / "img" / f"issue-{kind}-{scheme}.png", png(shot(page)))
            if kind == "phone":
                page.click("#next"); page.wait_for_timeout(200)
                write(DOCS / "img" / f"story-phone-{scheme}.png", png(shot(page)))
            page.close()
    for pic in json.loads((ENGINE / "site" / "widget" / "preview.json").read_text())["pictures"]:
        page = browser.new_page(viewport={"width": pic["width"], "height": pic["height"]}, device_scale_factor=2)
        page.set_content(f"<style>*{{margin:0}}svg{{display:block}}</style>{base64.b64decode(pic['src'].split(',', 1)[1]).decode()}")
        slug = pic["caption"].split(" (")[0].lower().replace(" ", "-")
        write(DOCS / "img" / f"widget-{slug}.png", png(shot(page, omit_background=True)))
        page.close()


def site_pictures(browser):
    """The demo's pages for the site's phone (cover, both stories, back page) and its week-ahead picture."""
    for scheme in ("light", "dark"):
        page = opened(browser, DOCS / "demo" / "issue.html", scheme, viewport={"width": 390, "height": 760}, device_scale_factor=2)
        for i in (0, 1, 2, 4):
            page.evaluate("i => { const b = document.getElementById('book'); b.scrollTo({left: i * b.clientWidth}) }", i)
            page.wait_for_timeout(150)
            write(DOCS / "site" / f"page-{i}-{scheme}.webp", lossy(shot(page)))
        page.close()
        page = opened(browser, DOCS / "demo" / "week.html", scheme, viewport={"width": 1200, "height": 760}, device_scale_factor=1.5)
        write(DOCS / "site" / f"week-{scheme}.webp", lossy(shot(page)))
        page.close()


def film(browser, tmp):
    """docs/demo.mp4: the page's own film mode (window.seek(t) draws second t), one frame at a time, no audio track."""
    ffmpeg = shutil.which("ffmpeg") or sys.exit("the film needs ffmpeg")
    page = browser.new_page(viewport={"width": FILM["width"], "height": FILM["height"]}, color_scheme="light")
    page.goto((DOCS / "index.html").as_uri() + "#film-record", wait_until="networkidle")
    page.evaluate("document.fonts.ready")
    page.wait_for_function("window.FILM_READY && [...document.querySelectorAll('#fpg img, .endcard img')].every(i => i.naturalWidth)")
    page.evaluate("async () => { for (let t = 0; t < 30; t++) window.seek(t); await document.fonts.ready; }")   # every font the film uses, loaded before frame 0
    frames = Path(tmp) / "frames"
    frames.mkdir()
    for i in range(round(FILM["fps"] * FILM["seconds"])):
        page.evaluate("t => window.seek(t)", i / FILM["fps"])
        (frames / f"{i:04d}.png").write_bytes(shot(page))
    browser.close()
    subprocess.run([ffmpeg, "-v", "error", "-y", "-framerate", str(FILM["fps"]), "-i", str(frames / "%04d.png"),
                    "-c:v", "libx264", "-preset", "slow", "-crf", "24", "-pix_fmt", "yuv420p", "-an", "-movflags", "+faststart",
                    "-map_metadata", "-1", "-fflags", "+bitexact", "-flags:v", "+bitexact", str(DOCS / "demo.mp4")], check=True)
    print(DOCS / "demo.mp4")
    write(DOCS / "site" / "poster.jpg", lossy((frames / f"{round(FILM['poster'] * FILM['fps']):04d}.png").read_bytes(), "JPEG"))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--chromium", help="a Chromium or headless-shell binary instead of Playwright's own")
    ap.add_argument("--film", action="store_true", help="also record docs/demo.mp4 and its poster (needs ffmpeg)")
    a = ap.parse_args()
    try:
        from playwright.sync_api import sync_playwright
        import PIL  # noqa: F401
    except ImportError:
        sys.exit("needs: pip install playwright pillow && python3 -m playwright install chromium")
    with tempfile.TemporaryDirectory() as tmp:
        for kind in ("issue", "week"):
            write(DOCS / "demo" / f"{kind}.html", page(kind, tmp))
        widget_files()
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=a.chromium)
            readme_pictures(browser)
            site_pictures(browser)
            browser.close()
            if a.film:
                film(p.chromium.launch(executable_path=a.chromium), tmp)


if __name__ == "__main__":
    main()
