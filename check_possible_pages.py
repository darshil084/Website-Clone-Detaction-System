
import asyncio
import aiohttp
import re
import xml.etree.ElementTree as ET
from urllib.parse import urljoin, urlparse, urldefrag

CONCURRENT = 50
TIMEOUT = 10

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0.0.0"
}

SKIP_EXT = {'.jpg','.jpeg','.png','.gif','.css','.js','.pdf','.svg',
            '.ico','.zip','.mp4','.mp3','.woff','.woff2','.ttf','.rar','.json'}

SITEMAP_PATHS = [
    "/sitemap.xml", "/sitemap_index.xml", "/sitemap/sitemap.xml",
    "/wp-sitemap.xml", "/sitemap1.xml", "/post-sitemap.xml",
    "/page-sitemap.xml",
]


# ── Fetch helpers ──

async def fetch(session, url):
    try:
        async with session.get(url, timeout=aiohttp.ClientTimeout(total=TIMEOUT),
                               allow_redirects=True) as resp:
            if resp.status == 200:
                return await resp.text(errors='replace')
    except Exception:
        pass
    return None


# ── Sitemap discovery ──

def parse_sitemap_xml(xml_text):
    """Return (page_urls, sub_sitemap_urls) from sitemap XML."""
    urls, subs = set(), set()
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return urls, subs

    ns = ""
    if root.tag.startswith("{"):
        ns = root.tag.split("}")[0] + "}"

    for tag in root.findall(f".//{ns}sitemap"):
        loc = tag.find(f"{ns}loc")
        if loc is not None and loc.text:
            subs.add(loc.text.strip())

    for tag in root.findall(f".//{ns}url"):
        loc = tag.find(f"{ns}loc")
        if loc is not None and loc.text:
            urls.add(loc.text.strip())

    return urls, subs


async def get_sitemap_pages(session, base_url):
    """Try all sitemap paths + robots.txt, return all found page URLs."""
    all_pages = set()

    # Check robots.txt for sitemap references
    robots = await fetch(session, f"{base_url}/robots.txt")
    sitemap_urls = set()
    if robots:
        for line in robots.splitlines():
            if line.strip().lower().startswith("sitemap:"):
                sitemap_urls.add(line.split(":", 1)[1].strip())

    # Try common sitemap paths
    tasks = [fetch(session, f"{base_url}{p}") for p in SITEMAP_PATHS]
    results = await asyncio.gather(*tasks)
    for i, text in enumerate(results):
        if text and ("</urlset>" in text or "</sitemapindex>" in text):
            sitemap_urls.add(f"{base_url}{SITEMAP_PATHS[i]}")

    # Process all sitemaps (including nested)
    processed = set()
    queue = list(sitemap_urls)
    while queue:
        batch = [u for u in queue if u not in processed]
        queue = []
        if not batch:
            break
        results = await asyncio.gather(*[fetch(session, u) for u in batch])
        for i, text in enumerate(results):
            processed.add(batch[i])
            if not text:
                continue
            urls, subs = parse_sitemap_xml(text)
            all_pages.update(urls)
            for s in subs:
                if s not in processed:
                    queue.append(s)

    return all_pages


# ── Crawler 

def extract_links(html, base_url, domain):
    links = set()
    # Normalize current page URL for same-page comparison
    current_page = urldefrag(base_url)[0].split('?')[0].rstrip('/')
    for match in re.finditer(r'href=["\']([^"\']+)', html):
        href = match.group(1)
        if href.startswith(('mailto:', 'javascript:', 'tel:', '#')):
            continue
        full = urljoin(base_url, href).split('#')[0].split('?')[0].rstrip('/')
        # Skip links that point back to the same page
        if full == current_page:
            continue
        parsed = urlparse(full)
        if parsed.netloc == domain and parsed.scheme in ('http', 'https'):
            if not any(full.lower().endswith(ext) for ext in SKIP_EXT):
                links.add(full or '/')

    # Remove /index.php duplicates
    cleaned = set()
    for url in links:
        if url.endswith("/index.php") and url.replace("/index.php", "") in links:
            continue
        cleaned.add(url)
    return cleaned


async def crawl_pages(session, start_url, already_found):
    """Crawl to find pages not already found via sitemap."""
    domain = urlparse(start_url).netloc
    visited = set(already_found)
    to_visit = {start_url.rstrip('/')}
    new_pages = set()

    while to_visit:
        batch = list(to_visit)[:CONCURRENT]
        to_visit.difference_update(batch)
        visited.update(batch)

        tasks = [fetch(session, url) for url in batch]
        results = await asyncio.gather(*tasks)

        for i, html in enumerate(results):
            if html is None:
                continue
            page = batch[i].rstrip('/')
            if urlparse(page).netloc == domain and page not in already_found:
                new_pages.add(page)
            for link in extract_links(html, batch[i], domain):
                if link not in visited:
                    to_visit.add(link)

        print(f"  🕷️ Crawler | New pages: {len(new_pages)} | Queue: {len(to_visit)}")

    return new_pages


# ── Helpers ────────────────────────────────────────────────────

def normalize_url(u):
    """Strip #fragment, ?query, trailing slash → canonical form."""
    clean = urldefrag(u)[0].split('?')[0].rstrip('/')
    return clean


# ── Main ──────────────────────────────────────────────────────

async def find_all_pages(url):
    base = f"{urlparse(url).scheme}://{urlparse(url).netloc}"
    base_norm = normalize_url(base)

    async with aiohttp.ClientSession(headers=HEADERS) as session:
        # Step 1: Sitemap
        print("📄 Step 1: Checking sitemaps...")
        sitemap_pages = await get_sitemap_pages(session, base)
        print(f"   ✅ Sitemap found {len(sitemap_pages)} pages\n")

        # Step 2: Crawler (finds what sitemap missed)
        print("🕷️ Step 2: Crawling for additional pages...")
        crawled_pages = await crawl_pages(session, url, sitemap_pages)
        print(f"   ✅ Crawler found {len(crawled_pages)} additional pages\n")

    all_pages = sitemap_pages | crawled_pages
    # Normalize all URLs: strip fragments, query params, trailing slash
    all_pages = {normalize_url(u) for u in all_pages}
    # Remove /index.php duplicates
    all_pages = {u for u in all_pages if not u.endswith("/index.php")}
    # Remove pages that are just the base URL (homepage) pointing to itself
    # Keep the base URL itself, but remove fragment-only variants
    return all_pages


if __name__ == "__main__":
    official = "https://softwingz.com/"
    suspect  = "https://atinfotech.com/"

    print(f"\n{'='*60}")
    print(f"🔍 Finding all pages for OFFICIAL: {official}")
    print(f"{'='*60}\n")
    official_pages = asyncio.run(find_all_pages(official))

    print(f"\n{'='*60}")
    print(f"🔍 Finding all pages for SUSPECT: {suspect}")
    print(f"{'='*60}\n")
    suspect_pages = asyncio.run(find_all_pages(suspect))

    # ── Print all Official pages ──
    print(f"\n{'='*60}")
    print(f"  OFFICIAL SITE PAGES  ({official})")
    print(f"{'='*60}")
    for p in sorted(official_pages):
        print(f"  {p}")
    print(f"\n  ✅ Total: {len(official_pages)} pages")

    # ── Print all Suspect pages ──
    print(f"\n{'='*60}")
    print(f"  SUSPECT SITE PAGES  ({suspect})")
    print(f"{'='*60}")
    for p in sorted(suspect_pages):
        print(f"  {p}")
    print(f"\n  ✅ Total: {len(suspect_pages)} pages")

    # ── Summary ──
    print(f"\n{'='*60}")
    print(f"           SUMMARY")
    print(f"{'='*60}")
    print(f"  Official pages : {len(official_pages)}")
    print(f"  Suspect pages  : {len(suspect_pages)}")
    print(f"{'='*60}")
