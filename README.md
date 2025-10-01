# Simple Crawler

A minimal Python crawler using `requests` and `BeautifulSoup`, now with optional `robots.txt` compliance and plain-text extraction (pages saved as .txt).

## Features
- Single-domain crawl starting from a root URL
- Saves each fetched page as plain text (`.txt`) into `output/<root-host>/...`
- Cleans previous `output/<root-host>` contents before a new crawl run (fresh snapshot)
- Generates an `index.json` containing metadata and a summary
- Simple CLI interface

## Installation

```bash
pip install -r requirements.txt
```

## Usage

```bash
python -m crawler.core https://example.com --max-pages 30 --delay 0.3
```
Or using the dedicated CLI module:
```bash
python -m crawler.cli https://example.com --max-pages 30 --delay 0.3
```

Robots handling: enabled by default. (Programmatic use: pass `respect_robots=False` to `crawl_site` to disable.) If `Crawl-delay` is present and larger than your provided `--delay`, it overrides the delay.

Output structure (text format):
```
output/
  example.com/
    index.txt
    about.txt
    index.json
```

## Notes
- Respects same-domain restriction (no external domain following)
- Honors `robots.txt` (Allow / Disallow + `Crawl-delay`)
- Basic error handling; skips non-text responses
- Adjust `--delay` (or rely on `Crawl-delay` if larger)

## Future Improvements
- Parallel fetching with rate limiting
- Deduplicate by content hash
 - robots meta tag (future)
```
