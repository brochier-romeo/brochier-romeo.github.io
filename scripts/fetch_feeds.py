#!/usr/bin/env python3
"""Pull Romeo's Letterboxd reviews and Substack posts / restacks into _data/ for the /social/ page.

Runs inside the GitHub Actions workflow (.github/workflows/pages.yml) before Jekyll builds the site. Standard library
only. It NEVER fails the build: if a source is down or changes shape, it prints a ::warning:: and keeps what is
already in _data/. New entries are merged in by id, so older entries stay even after they fall out of a feed, and
entries you add by hand (no "id") are left alone.

  _data/letterboxd.yml   reviews (diary entries that have review text)
  _data/substack.yml     posts and restacks
(The files are written as JSON, which is valid YAML, so Jekyll reads them as normal data files.)

Run it by hand to test:  python3 scripts/fetch_feeds.py
"""
import html
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path

LETTERBOXD_USER = "bro_romeo"
SUBSTACK_HANDLE = "broromeo"                      # https://substack.com/@broromeo
SUBSTACK_PUBLICATION = "https://broromeo.substack.com"

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "_data"
USER_AGENT = "Mozilla/5.0 (compatible; brochier-romeo.github.io feed sync; +https://brochier-romeo.github.io)"


def warn(message):
    print(f"::warning::{message}")


# ---------------------------------------------------------------------------------------------------- HTTP

def get(url, accept="*/*", tries=3):
    last = None
    for attempt in range(tries):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.read().decode("utf-8", errors="replace")
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            last = error
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"{url}: {last}")


def get_json(url):
    return json.loads(get(url, accept="application/json"))


# ----------------------------------------------------------------------------------------------- sanitising

class Sanitizer(HTMLParser):
    """Keeps a small, safe subset of HTML (text formatting, links, lists, quotes). Everything else is dropped."""
    KEEP = {"p", "br", "em", "strong", "i", "b", "blockquote", "ul", "ol", "li", "h3", "h4", "hr", "code", "pre", "a", "sup", "sub"}
    RENAME = {"h1": "h3", "h2": "h3", "h5": "h4", "h6": "h4"}
    DROP_CONTENT = {"script", "style", "figure", "iframe", "svg", "button", "form", "noscript", "picture", "video", "audio",
                    "object", "embed", "template", "head", "img", "input", "select", "textarea"}
    DROP_CLASS = re.compile(r"subscription-widget|button-wrapper|captioned-button|share-dialog|post-ufi|paywall|footnote-anchor|poll-embed|digest-post-embed")
    VOID = {"br", "hr", "img", "input"}

    def __init__(self, base=""):
        super().__init__(convert_charrefs=True)
        self.base = base
        self.out = []
        self.skip_tag = None
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if self.skip_tag:
            if tag == self.skip_tag:
                self.skip_depth += 1
            return
        classes = attrs.get("class") or ""
        if tag in self.DROP_CONTENT or self.DROP_CLASS.search(classes):
            if tag not in self.VOID:
                self.skip_tag, self.skip_depth = tag, 1
            return
        tag = self.RENAME.get(tag, tag)
        if tag not in self.KEEP:
            return                                   # unknown wrapper (div, span, section...): keep its content only
        if tag == "a":
            href = urllib.parse.urljoin(self.base, (attrs.get("href") or "").strip())
            if urllib.parse.urlparse(href).scheme in ("http", "https", "mailto"):
                self.out.append(f'<a href="{html.escape(href, quote=True)}" target="_blank" rel="noopener noreferrer">')
            else:
                self.out.append("<a>")
        elif tag in self.VOID:
            self.out.append(f"<{tag}>")
        else:
            self.out.append(f"<{tag}>")

    def handle_endtag(self, tag):
        if self.skip_tag:
            if tag == self.skip_tag:
                self.skip_depth -= 1
                if self.skip_depth == 0:
                    self.skip_tag = None
            return
        tag = self.RENAME.get(tag, tag)
        if tag in self.KEEP and tag not in self.VOID:
            self.out.append(f"</{tag}>")

    def handle_data(self, data):
        if not self.skip_tag:
            self.out.append(html.escape(data, quote=False))

    def result(self):
        text = "".join(self.out)
        text = re.sub(r"<p>(\s|<br>)*</p>", "", text)         # paragraphs left empty by removed images
        text = re.sub(r"<(a)>\s*</\1>", "", text)
        return text.strip()


def clean_html(raw, base=""):
    parser = Sanitizer(base)
    parser.feed(raw or "")
    parser.close()
    return parser.result()


def plain_text(raw):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", raw or ""))).strip()


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_date(value):
    """RFC 822 (RSS) or ISO 8601 (Substack API) -> UTC ISO string."""
    value = (value or "").strip()
    try:
        return iso(parsedate_to_datetime(value))
    except (TypeError, ValueError):
        pass
    return iso(datetime.fromisoformat(value.replace("Z", "+00:00")))


# --------------------------------------------------------------------------------------------- Letterboxd

def local(tag):
    return tag.rsplit("}", 1)[-1]


def fetch_letterboxd():
    url = f"https://letterboxd.com/{LETTERBOXD_USER}/rss/"
    root = ET.fromstring(get(url, accept="application/rss+xml, application/xml"))
    entries = []
    for item in root.iter("item"):
        fields = {local(child.tag): (child.text or "") for child in item}
        film = fields.get("filmTitle", "").strip()
        if not film:
            continue                                  # lists and other non-film items
        body = fields.get("description", "")
        body = re.sub(r"<p>\s*Watched on [^<]*</p>", "", body)       # watch-only entries just say this
        text = clean_html(body, base="https://letterboxd.com/")
        if not plain_text(text):
            continue                                  # logged / rated without writing a review
        rating = fields.get("memberRating", "").strip()
        entry = {
            "id": fields.get("guid", "").strip() or fields.get("link", "").strip(),
            "title": film,
            "year": int(fields["filmYear"]) if fields.get("filmYear", "").strip().isdigit() else "",
            "reviewed": parse_date(fields.get("pubDate")),
            "url": fields.get("link", "").strip(),
            "html": text,
        }
        if rating:
            value = float(rating)
            entry["rating"] = int(value) if value.is_integer() else value
        if fields.get("watchedDate"):
            entry["watched"] = fields["watchedDate"].strip()
        if fields.get("rewatch", "").strip().lower() == "yes":
            entry["rewatch"] = True
        entries.append(entry)
    return entries


# ----------------------------------------------------------------------------------------------- Substack

def substack_from_archive():
    """Every post, newest first, with full text where Substack makes it public."""
    posts = []
    offset = 0
    while True:
        page = get_json(f"{SUBSTACK_PUBLICATION}/api/v1/archive?sort=new&limit=25&offset={offset}")
        if not page:
            break
        posts.extend(page)
        if len(page) < 25 or offset > 500:
            break
        offset += 25
    return posts


def post_entry(item, existing_ids):
    slug = item.get("slug") or ""
    url = item.get("canonical_url") or f"{SUBSTACK_PUBLICATION}/p/{slug}"
    entry = {
        "id": f"post-{item.get('id') or slug}",
        "kind": "post",
        "title": (item.get("title") or "").strip(),
        "date": parse_date(item.get("post_date")),
        "url": url,
    }
    body = ""
    if slug and (entry["id"] not in existing_ids or not existing_ids[entry["id"]].get("html")):
        try:
            body = get_json(f"{SUBSTACK_PUBLICATION}/api/v1/posts/{slug}").get("body_html") or ""
        except Exception as error:                      # one bad post must not lose the others
            warn(f"Substack: could not load the text of '{entry['title']}': {error}")
    if body:
        entry["html"] = clean_html(body, base=SUBSTACK_PUBLICATION + "/")
    subtitle = (item.get("subtitle") or item.get("description") or "").strip()
    if subtitle:
        entry["excerpt"] = subtitle
    if item.get("audience") == "only_paid":
        entry["paid"] = True
    return entry


def substack_from_rss():
    root = ET.fromstring(get(f"{SUBSTACK_PUBLICATION}/feed", accept="application/rss+xml, application/xml"))
    entries = []
    for item in root.iter("item"):
        fields = {local(child.tag): (child.text or "") for child in item}
        link = fields.get("link", "").strip()
        entry = {
            "id": "post-" + (fields.get("guid", "").strip() or link),
            "kind": "post",
            "title": fields.get("title", "").strip(),
            "date": parse_date(fields.get("pubDate")),
            "url": link,
        }
        if fields.get("encoded"):
            entry["html"] = clean_html(fields["encoded"], base=SUBSTACK_PUBLICATION + "/")
        if fields.get("description", "").strip():
            entry["excerpt"] = plain_text(fields["description"])
        entries.append(entry)
    return entries


def fetch_substack_posts(existing):
    existing_ids = {e["id"]: e for e in existing if e.get("id")}
    try:
        return [post_entry(item, existing_ids) for item in substack_from_archive() if item.get("type", "newsletter") != "podcast"]
    except Exception as error:
        warn(f"Substack archive API failed ({error}); falling back to the RSS feed")
        return substack_from_rss()


def find_post(obj):
    """Depth-first search for something that looks like a Substack post object."""
    if isinstance(obj, dict):
        if obj.get("title") and (obj.get("canonical_url") or obj.get("slug")):
            return obj
        for value in obj.values():
            found = find_post(value)
            if found:
                return found
    elif isinstance(obj, list):
        for value in obj:
            found = find_post(value)
            if found:
                return found
    return None


def fetch_substack_restacks():
    """BEST EFFORT. Substack has no public feed for restacks, so this reads the (undocumented) profile feed that the
    Activity tab of https://substack.com/@broromeo uses. If its shape differs, nothing is added and the log says
    what was seen, so it can be fixed from the Actions log."""
    profile = get_json(f"https://substack.com/api/v1/user/{SUBSTACK_HANDLE}/public_profile")
    user_id = profile.get("id")
    if not user_id:
        raise RuntimeError("public_profile has no user id")
    feed = get_json(f"https://substack.com/api/v1/reader/feed/profile/{user_id}")
    items = feed.get("items") if isinstance(feed, dict) else None
    if not isinstance(items, list):
        raise RuntimeError(f"unexpected feed shape: {type(feed).__name__} with keys {list(feed)[:8] if isinstance(feed, dict) else ''}")

    entries, seen_types = [], {}
    for item in items:
        if not isinstance(item, dict):
            continue
        type_values = [str(item.get("type", ""))]
        context = item.get("context")
        if isinstance(context, dict):
            type_values.append(str(context.get("type", "")))
        for value in type_values:
            seen_types[value] = seen_types.get(value, 0) + 1
        if not any("restack" in value.lower() for value in type_values):
            continue
        post = find_post(item)
        if not post:
            continue
        bylines = post.get("publishedBylines") or post.get("bylines") or []
        author = (bylines[0].get("name") if bylines and isinstance(bylines[0], dict) else "") or ""
        note = ""
        comment = item.get("comment")
        if isinstance(comment, dict):
            note = (comment.get("body") or "").strip()
        when = context.get("timestamp") if isinstance(context, dict) else None
        if not when and isinstance(comment, dict):
            when = comment.get("date")
        if not when:
            when = post.get("post_date")
        entry = {
            "id": f"restack-{post.get('id') or post.get('slug')}",
            "kind": "restack",
            "title": (post.get("title") or "").strip(),
            "author": author,
            "date": parse_date(when) if when else iso(datetime.now(timezone.utc)),
            "url": post.get("canonical_url") or "",
        }
        excerpt = (post.get("subtitle") or post.get("description") or post.get("truncated_body_text") or "").strip()
        if excerpt:
            entry["excerpt"] = excerpt
        if note:
            entry["note"] = note
        entries.append(entry)
    print(f"Substack profile feed: {len(items)} items, types seen: {seen_types}, restacks found: {len(entries)}")
    return entries


# ------------------------------------------------------------------------------------------------ storing

def load(path):
    if not path.exists():
        return []
    text = "\n".join(line for line in path.read_text(encoding="utf-8").splitlines() if not line.lstrip().startswith("#"))
    try:
        data = json.loads(text) if text.strip() else []
    except json.JSONDecodeError:
        warn(f"{path.name} is not JSON-formatted; leaving it untouched")
        return None
    return data if isinstance(data, list) else []


def merge(existing, fetched, sort_key):
    by_id = {entry["id"]: entry for entry in existing if entry.get("id")}
    manual = [entry for entry in existing if not entry.get("id")]
    for entry in fetched:
        by_id[entry["id"]] = {**by_id.get(entry["id"], {}), **entry}
    merged = list(by_id.values()) + manual
    merged.sort(key=lambda entry: str(entry.get(sort_key, "")), reverse=True)
    return merged


def save(path, entries, title, source):
    header = (f"# {title}. Written by scripts/fetch_feeds.py from {source}; JSON is valid YAML.\n"
              "# New entries are merged in automatically. To hide one, delete it here; add your own by hand without an \"id\".\n")
    text = header + json.dumps(entries, indent=2, ensure_ascii=False) + "\n"
    if not path.exists() or path.read_text(encoding="utf-8") != text:
        path.write_text(text, encoding="utf-8")
        return True
    return False


def sync(name, path, fetchers, sort_key, title, source):
    existing = load(path)
    if existing is None:
        return
    fetched, failures = [], 0
    for label, fetch in fetchers:
        try:
            batch = fetch(existing) if fetch.__code__.co_argcount else fetch()
            fetched.extend(batch)
            print(f"{name}: {label} gave {len(batch)} entries")
        except Exception as error:
            failures += 1
            warn(f"{name}: {label} failed ({error}); keeping the entries already saved")
    if failures == len(fetchers) and not fetched:
        return
    changed = save(path, merge(existing, fetched, sort_key), title, source)
    print(f"{name}: {'updated' if changed else 'no changes'} ({path.relative_to(ROOT)})")


def main():
    DATA.mkdir(exist_ok=True)
    sync("Letterboxd", DATA / "letterboxd.yml", [("RSS feed", fetch_letterboxd)], "reviewed",
         "Letterboxd reviews", f"https://letterboxd.com/{LETTERBOXD_USER}/rss/")
    sync("Substack", DATA / "substack.yml",
         [("posts", fetch_substack_posts), ("restacks (best effort)", fetch_substack_restacks)], "date",
         "Substack posts and restacks", SUBSTACK_PUBLICATION)
    return 0


if __name__ == "__main__":
    sys.exit(main())
