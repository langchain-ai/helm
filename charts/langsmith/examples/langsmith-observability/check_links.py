"""Every link this bundle puts in front of a person resolves: each URL in the dashboards, the rules and the
docs it renders. Dzmitry Dubarau found a dashboard's "What to do" landing on a page that does not exist
(2026-12-11).

    python3 check_links.py            # offline: every SIGNALS.md anchor exists in this checkout
    python3 check_links.py --online   # and every web page answers, every docs anchor is on its page

A link to SIGNALS.md on main resolves once this branch is merged; offline it is checked against the file
here, which is the file main will hold.
"""

import json
import re
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from catalog.signals import REFERENCE  # noqa: E402

URL = re.compile(r"https?://[^\s\"'()<>\]\\|`]+")
TEXT = (".json", ".md", ".yaml", ".yml", ".py")
# Addresses that are not links a person follows: Datadog's per-pod templates, in-cluster services, and the
# string generate_dashboards.py derives dashboard ids from.
NOT_LINKS = re.compile(r"%%host%%|\.svc[.:/]|localhost|127\.0\.0\.1|example\.|github\.com/langchain-ai/helm/langsmith-observability/$")


def urls():
    """Every URL in every text file of the bundle, with the file it is first in."""
    found = {}
    for path in sorted(HERE.rglob("*")):
        if path.suffix not in TEXT or "__pycache__" in path.parts or path.name == "check_links.py":
            continue
        for url in URL.findall(path.read_text()):
            url = url.rstrip(".,;:")
            if NOT_LINKS.search(url):
                continue
            if "${" in url or "$__" in url or "{{" in url:
                url = url.split("#")[0]  # a link Grafana completes per row; its page is checked
            found.setdefault(url, str(path.relative_to(HERE)))
    return found


def anchors_here():
    return set(re.findall(r'<a id="([^"]+)"></a>', (HERE / "SIGNALS.md").read_text()))


def offline(found):
    """Each SIGNALS.md#anchor names an anchor the file has."""
    have = anchors_here()
    return [f"{url} (in {where}): no anchor {url.split('#')[1]!r} in SIGNALS.md"
            for url, where in found.items() if url.startswith(REFERENCE + "#") and url.split("#")[1] not in have]


def relative():
    """Each markdown link between the bundle's files names a file that exists, and an anchor it has."""
    problems = []
    for md in sorted(HERE.rglob("*.md")):
        for target in re.findall(r"\]\((?!https?:|#|mailto:)([^)\s]+)\)", md.read_text()):
            path, _, anchor = target.partition("#")
            file = (md.parent / path).resolve()
            if not file.exists():
                problems.append(f"{target} (in {md.relative_to(HERE)}): no such file")
            elif anchor and file.suffix == ".md" and anchor not in set(re.findall(r'<a id="([^"]+)"', file.read_text())) | {
                    re.sub(r"[^a-z0-9 -]", "", h.lower()).strip().replace(" ", "-") for h in re.findall(r"^#+ (.+)$", file.read_text(), re.M)}:
                problems.append(f"{target} (in {md.relative_to(HERE)}): no anchor {anchor!r}")
    return problems


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "langsmith-observability-link-check"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.status, response.read().decode("utf-8", "replace")


def online(found):
    """Each page answers, and each anchor on a page other than SIGNALS.md is an id on it."""
    pages, problems = {}, []
    for url, where in sorted(found.items()):
        page, _, anchor = url.partition("#")
        if page == REFERENCE:
            continue  # on main once merged; offline() checks it against this checkout
        if page not in pages:
            try:
                pages[page] = fetch(page)
            except Exception as error:  # noqa: BLE001 - every failure is a broken link to report
                pages[page] = (getattr(error, "code", None), str(error))
        status, body = pages[page]
        if status is None or status >= 400:
            problems.append(f"{url} (in {where}): {status or body[:80]}")
        elif anchor and f'id="{anchor}"' not in body and f"id='{anchor}'" not in body:
            problems.append(f"{url} (in {where}): the page has no anchor {anchor!r}")
    return problems


def main():
    found = urls()
    problems = offline(found) + relative() + (online(found) if "--online" in sys.argv else [])
    for p in problems:
        print(f"BROKEN {p}")
    print(f"{len(found)} links, {len(problems)} broken")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
