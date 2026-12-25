#!/usr/bin/env python3
"""Update sitemap and Article dates for significant changes to indexable pages."""
import argparse
import datetime
import re
import subprocess
from pathlib import Path
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

NS = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
DATE = re.compile(r'("dateModified"\s*:\s*")[^"]+(")')
BLOCK = re.compile(r"<url>.*?</url>", re.S)

def git(*args):
    return subprocess.check_output(["git", *args], text=True)

def content(html):
    # Date-only repairs and social-preview markup do not change the page's content.
    html = re.sub(r"<!--.*?-->", "", html, flags=re.S)
    html = DATE.sub(r'\g<1>DATE\g<2>', html)
    html = re.sub(r'<meta\b[^>]*(?:property|name)="(?:og:[^"]+|twitter:[^"]+|article:modified_time|robots)"[^>]*>', '', html, flags=re.I)
    return re.sub(r"\s+", " ", html).strip()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, help="Base commit to compare against")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    today = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    sitemap = Path("sitemap.xml")
    original = sitemap.read_text(encoding="utf-8")
    changed = set(git("diff", "--name-only", args.base).splitlines())
    updates = {}
    entries = {}
    for node in ET.fromstring(original).findall("s:url", NS):
        url = node.findtext("s:loc", namespaces=NS)
        date = node.findtext("s:lastmod", namespaces=NS)
        parsed = urlsplit(url)
        if parsed.scheme != "https" or parsed.netloc != "timbrana.com":
            raise ValueError(f"Unexpected sitemap URL: {url}")
        path = parsed.path.lstrip("/")
        page = path + "index.html" if not path or path.endswith("/") else path
        if url in entries:
            raise ValueError(f"Duplicate URL: {url}")
        entries[url] = page
        if date:
            datetime.date.fromisoformat(date)
        new = Path(page).read_text(encoding="utf-8")
        if not all(f'property="og:{tag}"' in new for tag in ("title", "description", "type", "url", "image")):
            raise ValueError(f"Missing Open Graph metadata: {page}")
        if page in changed:
            try:
                old = git("show", f"{args.base}:{page}")
            except subprocess.CalledProcessError:
                old = ""
        else:
            old = new
        local = bool(path and path.endswith("/") and any(
            p.startswith(path) and p.endswith((".js", ".css")) and p.rsplit("/", 1)[0] == path.rstrip("/")
            for p in changed))
        meaningful = content(new) != content(old) or local
        target = max(today, date or today) if meaningful else date
        if not target:
            raise ValueError(f"Missing lastmod for unchanged page: {page}")
        if DATE.search(new):
            corrected = DATE.sub(lambda m: m[1] + target + m[2], new)
            if corrected != new:
                updates[page] = corrected
        if target != date:
            def replace(match):
                block = match[0]
                if f"<loc>{url}</loc>" not in block:
                    return block
                if "<lastmod>" in block:
                    return re.sub(r"<lastmod>[^<]*</lastmod>", f"<lastmod>{target}</lastmod>", block)
                return block.replace("</url>", f"<lastmod>{target}</lastmod></url>")
            original = BLOCK.sub(replace, original)
    if original != sitemap.read_text(encoding="utf-8"):
        updates[str(sitemap)] = original
    if args.check and updates:
        raise SystemExit("SEO dates need updating: " + ", ".join(updates))
    for path, result in updates.items():
        Path(path).write_text(result, encoding="utf-8")
        print(f"Updated {path}")
    print(f"Validated {len(entries)} indexed pages.")

if __name__ == "__main__":
    main()
