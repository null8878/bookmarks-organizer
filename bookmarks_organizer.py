#!/usr/bin/env python3
"""bookmarks_organizer.py - organize a Chrome bookmarks export.

Reads a Chrome 'Bookmarks' JSON file and can:
  - list top-level folders
  - find duplicate URLs
  - export a sorted markdown file
  - check which URLs are broken (HTTP status), concurrently

Usage:
  python3 bookmarks_organizer.py --bookmarks ./Bookmarks
  python3 bookmarks_organizer.py --bookmarks ./Bookmarks --list-folders
  python3 bookmarks_organizer.py --bookmarks ./Bookmarks --duplicates
  python3 bookmarks_organizer.py --bookmarks ./Bookmarks --export out.md
  python3 bookmarks_organizer.py --bookmarks ./Bookmarks --check-broken
"""

import argparse
import json
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlparse

USER_AGENT = "bookmarks-organizer/1.0"


def load_bookmarks(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def walk_children(node, folder_path, bookmarks, folders):
    for child in node.get("children", []):
        name = child.get("name", "")
        if child.get("type") == "folder":
            folders.append((name, child))
            walk_children(child, folder_path + "/" + name, bookmarks, folders)
        elif child.get("type") == "url":
            url = child.get("url", "")
            if url:
                bookmarks.append({
                    "name": name,
                    "url": url,
                    "folder": folder_path,
                    "date_added": int(child.get("date_added", "0")),
                })


def collect(path):
    data = load_bookmarks(path)
    roots = data.get("roots", {})
    bookmarks, folders = [], []
    for root in roots.values():
        walk_children(root, "", bookmarks, folders)
    return bookmarks, folders


def cmd_folders(folders):
    print("Folders:")
    for name, _ in folders:
        print(f"  {name}")


def cmd_duplicates(bookmarks):
    by_url = {}
    for b in bookmarks:
        key = b["url"].rstrip("/")
        by_url.setdefault(key, []).append(b)
    dupes = {k: v for k, v in by_url.items() if len(v) > 1}
    if not dupes:
        print("No duplicate URLs found.")
        return
    print(f"{len(dupes)} URL(s) appear more than once:")
    for url, entries in sorted(dupes.items()):
        print(f"  {url}")
        for e in entries:
            print(f"      {e['folder']} :: {e['name']}")


def cmd_export(bookmarks, out):
    def sort_key(b):
        return (b["folder"].lower(), b["name"].lower())
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("# Bookmarks\n\n")
        current = None
        for b in sorted(bookmarks, key=sort_key):
            if b["folder"] != current:
                current = b["folder"]
                fh.write(f"\n## {current or '(unsorted)'}\n\n")
            fh.write(f"- [{b['name']}]({b['url']})\n")
    print(f"Exported {len(bookmarks)} bookmarks to {out}.")


def is_broken(url):
    try:
        req = urllib.request.Request(url, method="HEAD",
                                     headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=15) as resp:
            return url, resp.status, False
    except urllib.error.HTTPError as e:
        return url, e.code, True
    except (urllib.error.URLError, ValueError, OSError) as e:
        return url, str(e), True


def cmd_check(bookmarks, workers=10):
    urls = list({b["url"] for b in bookmarks})
    print(f"Checking {len(urls)} unique URLs...")
    broken = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(is_broken, u): u for u in urls}
        for future in as_completed(futures):
            url, status, bad = future.result()
            if bad:
                broken.append((url, status))
    if not broken:
        print("All URLs are reachable.")
        return
    print(f"{len(broken)} broken URL(s):")
    for url, status in sorted(broken):
        print(f"  [{status}] {url}")


def main():
    parser = argparse.ArgumentParser(
        prog="bookmarks-organizer",
        description="Analyze a Chrome bookmarks export.")
    parser.add_argument("--bookmarks", required=True,
                        help="path to the Chrome 'Bookmarks' JSON file")
    parser.add_argument("--list-folders", action="store_true",
                        help="list all folders")
    parser.add_argument("--duplicates", action="store_true",
                        help="find duplicate URLs")
    parser.add_argument("--export", metavar="FILE",
                        help="export a sorted markdown file")
    parser.add_argument("--check-broken", action="store_true",
                        help="check URLs with concurrent HTTP HEAD requests")
    parser.add_argument("--workers", type=int, default=10,
                        help="concurrency for --check-broken (default: 10)")
    args = parser.parse_args()

    try:
        bookmarks, folders = collect(args.bookmarks)
    except FileNotFoundError:
        sys.exit(f"Bookmarks file not found: {args.bookmarks}")
    except json.JSONDecodeError:
        sys.exit(f"{args.bookmarks} is not valid JSON.")

    print(f"Loaded {len(bookmarks)} bookmarks, {len(folders)} folders.")

    if not (args.list_folders or args.duplicates or args.export or args.check_broken):
        parser.print_help()
        sys.exit(1)

    if args.list_folders:
        cmd_folders(folders)
    if args.duplicates:
        cmd_duplicates(bookmarks)
    if args.export:
        cmd_export(bookmarks, args.export)
    if args.check_broken:
        cmd_check(bookmarks, args.workers)


if __name__ == "__main__":
    main()
