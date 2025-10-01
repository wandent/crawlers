import os
import shutil
import re
import time
import json
import hashlib
from urllib.parse import urlparse, urljoin
from collections import deque
from typing import Set, Dict, List, Optional, Tuple, TypedDict, Union, cast

import requests
from bs4 import BeautifulSoup

USER_AGENT = "SimpleCrawler/1.1 (+https://example.com)"
DEFAULT_MAX_PAGES = 50
DEFAULT_TIMEOUT = 10


def sanitize_dir_name(url: str) -> str:
    parsed = urlparse(url)
    host = parsed.netloc or parsed.path
    safe = re.sub(r"[^a-zA-Z0-9_.-]", "-", host)
    return safe.lower().strip("-") or "site"


def fetch(url: str, timeout: int = DEFAULT_TIMEOUT) -> Optional[str]:
    try:
        resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
        if resp.status_code == 200 and "text" in resp.headers.get("Content-Type", ""):
            return resp.text
    except requests.RequestException:
        return None
    return None


# ---------------- robots.txt handling ---------------- #

class RobotsRules:
    """Holds parsed robots.txt rules for a single site."""

    def __init__(self, allow: List[str], disallow: List[str], crawl_delay: Optional[float]):
        # store lists of path prefixes
        self.allow = allow
        self.disallow = disallow
        self.crawl_delay = crawl_delay

    def allowed(self, path: str) -> bool:
        # Longest matching rule decides; Allow wins ties
        matches: List[Tuple[str, str]] = []  # (type, pattern)
        for pat in self.allow:
            if path.startswith(pat):
                matches.append(("allow", pat))
        for pat in self.disallow:
            if path.startswith(pat):
                matches.append(("disallow", pat))
        if not matches:
            return True
        # choose longest pattern length; if tie choose allow
        matches.sort(key=lambda x: (len(x[1]), 1 if x[0] == "allow" else 0), reverse=True)
        top = matches[0]
        return top[0] == "allow"


def fetch_robots(root_url: str) -> Optional[str]:
    parsed = urlparse(root_url)
    if not parsed.scheme or not parsed.netloc:
        return None
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    try:
        resp = requests.get(robots_url, headers={"User-Agent": USER_AGENT}, timeout=5)
        if resp.status_code == 200 and len(resp.text) < 600_000:
            return resp.text
    except requests.RequestException:
        return None
    return None


class _RobotsGroup(TypedDict, total=False):
    user_agents: List[str]
    allow: List[str]
    disallow: List[str]
    crawl_delay: Optional[float]


def parse_robots(content: str) -> List[_RobotsGroup]:
    groups: List[_RobotsGroup] = []
    current: _RobotsGroup = {"user_agents": [], "allow": [], "disallow": [], "crawl_delay": None}
    for raw_line in content.splitlines():
        line = raw_line.split('#', 1)[0].strip()
        if not line:
            # blank line separates groups
            if current["user_agents"]:
                groups.append(current)
            current = {"user_agents": [], "allow": [], "disallow": [], "crawl_delay": None}
            continue
        if ':' not in line:
            continue
        field, value = line.split(':', 1)
        field_l = field.strip().lower()
        value = value.strip()
        if field_l == 'user-agent':
            current["user_agents"].append(value.lower())
        elif field_l == 'allow':
            current["allow"].append(value or '/')
        elif field_l == 'disallow':
            current["disallow"].append(value or '/')
        elif field_l == 'crawl-delay':
            try:
                current["crawl_delay"] = float(value)
            except ValueError:
                pass
    if current["user_agents"]:
        groups.append(current)
    return groups


def select_group(groups: List[_RobotsGroup], agent_token: str) -> RobotsRules:
    agent_token = agent_token.lower()
    best: Optional[_RobotsGroup] = None
    best_len = -1
    for g in groups:
        for ua in g["user_agents"]:  # type: ignore[index]
            if ua == '*' or ua in agent_token:
                if len(ua) > best_len:
                    best = g
                    best_len = len(ua)
    if not best:
        return RobotsRules([], [], None)
    allow = cast(List[str], best.get("allow", []))
    disallow = cast(List[str], best.get("disallow", []))
    cd = cast(Optional[float], best.get("crawl_delay"))
    return RobotsRules(allow, disallow, cd)


def load_robots_rules(root_url: str) -> RobotsRules:
    content = fetch_robots(root_url)
    if not content:
        return RobotsRules([], [], None)
    groups = parse_robots(content)
    return select_group(groups, USER_AGENT)


def extract_links(html: str, base_url: str) -> List[str]:
    soup = BeautifulSoup(html, "html.parser")
    links = []
    for a in soup.find_all("a", href=True):
        href = a.get("href")
        if href.startswith("#") or href.lower().startswith("javascript:"):
            continue
        abs_url = urljoin(base_url, href)
        links.append(abs_url)
    return links


def same_domain(root: str, candidate: str) -> bool:
    r, c = urlparse(root), urlparse(candidate)
    return (r.netloc == c.netloc) and c.scheme in ("http", "https")


def hash_content(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8", errors="ignore")).hexdigest()


def save_page(output_dir: str, url: str, html: str) -> Dict:
    # Convert HTML to plain text (strip tags) for storage
    soup = BeautifulSoup(html, "html.parser")
    text_content = soup.get_text(separator="\n", strip=True)

    parsed = urlparse(url)
    path = parsed.path.rstrip("/") or "index"
    path_safe = re.sub(r"[^a-zA-Z0-9_.-/]", "-", path)
    if path_safe.startswith("/"):
        path_safe = path_safe[1:]
    if len(path_safe) > 150:
        path_safe = path_safe[:150]
    # Remove .html extension if present; we'll store as .txt
    if path_safe.endswith('.html'):
        path_safe = path_safe[:-5] or 'index'
    fname = f"{path_safe}.txt"
    full_path = os.path.join(output_dir, fname)
    os.makedirs(os.path.dirname(full_path), exist_ok=True)
    with open(full_path, "w", encoding="utf-8") as f:
        f.write(text_content)
    return {"url": url, "file": os.path.relpath(full_path, output_dir), "sha256": hash_content(text_content)}


def crawl_site(root_url: str, max_pages: int = DEFAULT_MAX_PAGES, delay: float = 0.5, output_base: str = "output", respect_robots: bool = True) -> Dict:
    root_url = root_url.rstrip("/")
    folder_name = sanitize_dir_name(root_url)
    output_dir = os.path.join(output_base, folder_name)
    # Clean previous crawl output for this site (fresh snapshot)
    if os.path.isdir(output_dir):
        for name in os.listdir(output_dir):
            path = os.path.join(output_dir, name)
            try:
                if os.path.isfile(path) or os.path.islink(path):
                    os.unlink(path)
                else:
                    shutil.rmtree(path)
            except OSError:
                pass
    else:
        os.makedirs(output_dir, exist_ok=True)

    robots = load_robots_rules(root_url) if respect_robots else RobotsRules([], [], None)
    # Override delay if crawl-delay present (be polite) but don't increase frequency (i.e., only if higher)
    if robots.crawl_delay and robots.crawl_delay > delay:
        delay = robots.crawl_delay

    visited: Set[str] = set()
    to_visit: deque[str] = deque([root_url])

    index: List[Dict] = []
    start_time = time.time()

    while to_visit and len(visited) < max_pages:
        url = to_visit.popleft()
        if url in visited:
            continue
        if respect_robots:
            path = urlparse(url).path or '/'
            if not robots.allowed(path):
                visited.add(url)
                continue
        html = fetch(url)
        visited.add(url)
        if html is None:
            continue
        meta = save_page(output_dir, url, html)
        index.append(meta)
        links = extract_links(html, url)
        for link in links:
            if link not in visited and same_domain(root_url, link):
                if not respect_robots:
                    to_visit.append(link)
                else:
                    link_path = urlparse(link).path or '/'
                    if robots.allowed(link_path):
                        to_visit.append(link)
        if delay:
            time.sleep(delay)

    summary = {
        "root_url": root_url,
        "pages_saved": len(index),
        "output_dir": output_dir,
        "elapsed_sec": round(time.time() - start_time, 2),
        "max_pages": max_pages,
        "respect_robots": respect_robots,
        "robots_allow": len(robots.allow),
        "robots_disallow": len(robots.disallow),
        "effective_delay": delay,
    "content_format": "text/plain",
    }

    with open(os.path.join(output_dir, "index.json"), "w", encoding="utf-8") as f:
        json.dump({"summary": summary, "pages": index}, f, indent=2)

    return summary


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Simple site crawler")
    parser.add_argument("url", help="Root URL to crawl (e.g. https://example.com)")
    parser.add_argument("--max-pages", type=int, default=DEFAULT_MAX_PAGES, help="Maximum pages to crawl")
    parser.add_argument("--delay", type=float, default=0.5, help="Delay between requests (seconds)")
    parser.add_argument("--output", default="output", help="Base output folder")
    args = parser.parse_args()

    result = crawl_site(args.url, max_pages=args.max_pages, delay=args.delay, output_base=args.output)
    print(json.dumps(result, indent=2))
