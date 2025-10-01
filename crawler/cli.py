import json
import argparse
from .core import crawl_site, DEFAULT_MAX_PAGES


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Simple BeautifulSoup-based crawler")
    p.add_argument("url", help="Root URL to crawl (e.g. https://example.com)")
    p.add_argument("--max-pages", type=int, default=DEFAULT_MAX_PAGES, help="Maximum pages to crawl")
    p.add_argument("--delay", type=float, default=0.5, help="Delay between requests in seconds")
    p.add_argument("--output", default="output", help="Base output directory")
    return p


def main():
    parser = build_parser()
    args = parser.parse_args()
    summary = crawl_site(args.url, max_pages=args.max_pages, delay=args.delay, output_base=args.output)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
