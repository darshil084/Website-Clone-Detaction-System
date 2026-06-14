import logging
from playwright.sync_api import sync_playwright
from urllib.parse import urlparse

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

# ---- EDIT THESE URLs ----
OFFICIAL_SITE = "https://yomovies.pizza/"
SUSPECT_SITE = "https://prmovies.tours/"
# -------------------------

# Common services used by almost every site — skip these
SAFE_DOMAINS = [
    "googleapis.com", "gstatic.com", "google.com",
    "googletagmanager.com", "google-analytics.com",
    "cloudflare.com", "cloudflareinsights.com",
    "amazonaws.com", "m.media-amazon.com",
    "twitter.com", "twimg.com",
    "facebook.com", "fbcdn.net",
    "sharethis.com",
    "jsdelivr.net", "bootstrapcdn.com",
    "cdnjs.cloudflare.com",
    "youtube.com", "ytimg.com",
]


def is_safe_domain(domain):
    """Check if domain is a common service (proper suffix match)."""
    domain = domain.lower()
    for safe in SAFE_DOMAINS:
        if domain == safe or domain.endswith("." + safe):
            return True
    return False


def get_external_resources(url, wait=15000):
    """Open a URL, capture all suspicious external requests, return as a set."""

    page_domain = urlparse(url).netloc.lower()
    external = set()

    with sync_playwright() as p:

        browser = p.chromium.launch(
            headless=False,
            slow_mo=100,
            args=["--disable-blink-features=AutomationControlled"]
        )

        page = browser.new_page(
            viewport={"width": 1366, "height": 768}
        )

        def on_request(request):
            try:
                parsed = urlparse(request.url)
                if not parsed.netloc:
                    return
                req_domain = parsed.netloc.lower()
                # Skip own domain
                if page_domain in req_domain or req_domain in page_domain:
                    return
                # Skip common services
                if is_safe_domain(req_domain):
                    return
                external.add(req_domain)
            except Exception:
                pass

        page.on("request", on_request)

        try:
            page.goto(url, timeout=60000)
            page.wait_for_load_state("domcontentloaded")
            page.wait_for_timeout(wait)
        except Exception as e:
            logger.warning(f"Issue loading {url}: {e}")

        browser.close()

    return external


def resource_clone_score(official_url, suspect_url):
    """Return a 0.0–1.0 score: ratio of shared suspicious resources."""
    official_domains = get_external_resources(official_url)
    suspect_domains = get_external_resources(suspect_url)
    shared = official_domains & suspect_domains
    if not official_domains:
        return 0.0
    return round(len(shared) / len(official_domains), 3)


if __name__ == "__main__":

    print(f"\nOFFICIAL: {OFFICIAL_SITE}")
    print(f"SUSPECT : {SUSPECT_SITE}\n")

    logger.info("Fetching official site...")
    official_domains = get_external_resources(OFFICIAL_SITE)

    logger.info("Fetching suspect site...")
    suspect_domains = get_external_resources(SUSPECT_SITE)

    # --- Compare ---
    shared = official_domains & suspect_domains

    print("=" * 50)
    print(f"Official site suspicious resources ({len(official_domains)}):")
    for d in sorted(official_domains):
        tag = " ⚠️ ALSO ON SUSPECT" if d in shared else ""
        print(f"  - {d}{tag}")
    if not official_domains:
        print("  None found")

    print(f"\nSuspect site suspicious resources ({len(suspect_domains)}):")
    for d in sorted(suspect_domains):
        tag = " ⚠️ ALSO ON OFFICIAL" if d in shared else ""
        print(f"  - {d}{tag}")
    if not suspect_domains:
        print("  None found")

    print("=" * 50)

    if shared:
        print(f"\n🔴 SHARED SUSPICIOUS RESOURCES ({len(shared)}):")
        for d in sorted(shared):
            print(f"  - {d}")
        score = len(shared) / len(official_domains) if official_domains else 0
        print(f"\n📊 {len(shared)}/{len(official_domains)} suspicious resources matched ({score:.0%})")
    else:
        print("\n✅ No shared suspicious resources found.")
