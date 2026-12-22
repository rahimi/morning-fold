"""Every web address in the engine's tracked files is on a short allowlist.

The engine is public. A real news outlet, podcast feed or any other source a paper reads must never
appear in it, not even in the example instance: examples use invented names on reserved hosts
(*.invalid, example.com). Tools may name the services they call; each one is listed here with why.
"""
import gzip
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Services the tools or pages themselves use (never a source a paper reads).
ALLOWED = {
    "claude.ai": "artifact links in docs and the widget",
    "github.com": "the engine's own repository",
    "rahimi.github.io": "the engine's own project site (GitHub Pages from docs/), linked from the README",
    "api.github.com": "the feedback relay files issues",
    "huggingface.co": "speech models for transcription and the audio edition",
    "fonts.googleapis.com": "web fonts in the issue template",
    "fonts.gstatic.com": "web fonts in the issue template",
    "itunes.apple.com": "fetch.py podcast-find looks up a show's feed in Apple's public directory",
    "morning-fold-relay.morning-fold.workers.dev": "the project's own feedback relay",
    "www.contributor-covenant.org": "attribution the code of conduct's licence requires",
    "download.pytorch.org": "speak.py install takes torch's CPU build from the PyTorch index on Linux",
    "creativecommons.org": "the licence link the German voice model's CC BY credit carries (model/TTS.json, AUDIO.md)",
}
# Reserved for documentation and examples (RFC 2606 / 6761), or placeholders.
RESERVED = re.compile(r"(^|\.)(example\.(com|org|net)|invalid|test|localhost)$|^(host|claude|x)$")

URL = re.compile(r"https?://([A-Za-z0-9.-]+)")
# The SVG namespace every standalone .svg declares: an identifier, never fetched. Only this exact attribute.
SVG_NS = 'xmlns="http://www.w3.org/2000/svg"'
# Bare domains such as "<name>.<tld>/feed" without a scheme.
BARE = re.compile(r"(?<![\w@./-])((?:[a-z0-9-]+\.)+(?:com|net|org|de|co\.uk|uk|ws|bm|fm|io|news|info|eu|ch|at|fr))(?=/)", re.I)


def tracked():
    try:
        out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    return [ROOT / p for p in out.decode().split("\0") if p]


def text(path):
    raw = path.read_bytes()
    if path.suffix == ".gz":
        raw = gzip.decompress(raw)
    if b"\0" in raw[:4096]:
        return None
    return raw.decode("utf-8", "replace")


def hosts(line):
    line = line.replace(SVG_NS, "").replace(SVG_NS.replace('"', "'"), "")   # also inside a CSS data: URI
    return URL.findall(line) + BARE.findall(line)


def ok(host):
    host = host.lower().rstrip(".")
    return host in ALLOWED or bool(RESERVED.search(host))


class PublicHosts(unittest.TestCase):
    def test_only_allowed_hosts(self):
        files = tracked()
        if files is None:
            self.skipTest("not a git checkout")
        bad = []
        for f in files:
            if not f.is_file():
                continue
            body = text(f)
            if body is None:
                continue
            for n, line in enumerate(body.splitlines(), 1):
                for host in hosts(line):
                    if not ok(host):
                        bad.append(f"{f.relative_to(ROOT)}:{n}: {host}")
        self.assertEqual(bad, [], "hosts not on the allowlist (real sources must never be in the engine):\n"
                         + "\n".join(bad))

    def test_detects_a_real_outlet(self):
        fake = "outlet" + ".co" + ".uk"  # built at runtime so this file passes its own scan
        self.assertFalse(ok("www." + fake))
        self.assertEqual(BARE.findall(f" see {fake}/feed "), [fake])
        self.assertTrue(ok("aldine-insurance-wire.example.invalid"))
        self.assertEqual(hosts(f'<svg {SVG_NS} width="1">'), [])
        self.assertEqual(hosts("mask:url(\"data:image/svg+xml,<svg " + SVG_NS.replace('"', "'") + ">\")"), [])
        other = "http" + "://www.w3" + ".org/TR/SVG2/"  # any other w3.org address still fails
        self.assertEqual([h for h in hosts(f"<a href='{other}'>") if not ok(h)], ["www.w3.org"])


if __name__ == "__main__":
    unittest.main()
