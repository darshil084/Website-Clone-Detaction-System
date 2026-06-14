
import os
import asyncio
from urllib.parse import urlparse
from io import BytesIO

from playwright.async_api import async_playwright
import imagehash
from PIL import Image

import re
from bs4 import BeautifulSoup
from resource_clone_check import is_safe_domain


async def fetch_all_from_site(browser, url, screenshot_path):

    page_domain = urlparse(url).netloc.lower()
    external = set()

    def on_request(req):
        try:
            rd = urlparse(req.url).netloc.lower()
            if not rd or page_domain in rd or rd in page_domain:
                return
            if is_safe_domain(rd):
                return
            external.add(rd)
        except:
            pass

    page = await browser.new_page(
        viewport={"width": 1366, "height": 768}
    )
    page.on("request", on_request)

    text = ""
    html = ""

    try:
        await page.goto(url, timeout=60000)
        await page.wait_for_load_state("domcontentloaded")
        await page.wait_for_timeout(20000)

        # grab HTML
        html = await page.content()

        # Scroll full page to trigger lazy-loaded JS content
        await page.evaluate("""
            async () => {
                await new Promise((resolve) => {
                    let resolved = false;
                    const done = () => { if (!resolved) { resolved = true; resolve(); } };

                    // Hard timeout: take screenshot after 5 seconds no matter what
                    setTimeout(done, 5000);

                    const distance = 300;
                    let lastHeight = 0;
                    let sameCount = 0;
                    const timer = setInterval(() => {
                        window.scrollBy(0, distance);
                        const currentHeight = document.body.scrollHeight;
                        if (window.scrollY + window.innerHeight >= currentHeight) {
                            if (currentHeight === lastHeight) {
                                sameCount++;
                            } else {
                                sameCount = 0;
                            }
                            lastHeight = currentHeight;
                            if (sameCount >= 3) {
                                clearInterval(timer);
                                window.scrollTo(0, 0);
                                setTimeout(done, 500);
                            }
                        }
                    }, 100);
                });
            }
        """)
        await page.wait_for_timeout(2000)

        # grab screenshot
        os.makedirs(os.path.dirname(screenshot_path), exist_ok=True)
        await page.screenshot(path=screenshot_path, full_page=True)

        # extract visible text from HTML
        soup = BeautifulSoup(html, "lxml")
        for tag in soup(["script", "style", "noscript", "meta", "link"]):
            tag.decompose()
        text = soup.get_text(separator=" ", strip=True)
        text = re.sub(r'\s+', ' ', text).strip()

    except Exception as e:
        print(f"⚠️ Error loading {url}: {e}")
    finally:
        await page.close()

    return text, html, external


async def fetch_favicon(browser, url):
    """Download favicon (goes to Google API, not the actual site)."""
    domain = urlparse(url).netloc
    fav_url = f"https://www.google.com/s2/favicons?domain={domain}&sz=64"
    page = await browser.new_page()
    try:
        resp = await page.goto(fav_url, timeout=30000)
        img_bytes = await resp.body()
        return Image.open(BytesIO(img_bytes)).convert("RGB")
    except Exception as e:
        print(f"⚠️ Favicon failed for {url}: {e}")
        return None
    finally:
        await page.close()


# =============================================
#  MAIN  (direct URLs, no crawler)
# =============================================

async def async_main(suspect_url, official_url):
    """Compare ONE suspect URL against ONE official URL (no crawling)."""

    print("=" * 60)
    print("  Opening ONE browser, comparing direct links...")
    print("=" * 60)

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            channel="chrome",
            headless=False, slow_mo=100,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--window-position=-32000,-32000",
            ]
        )

        # ── Fetch both pages ──
        print(f"\n📥 Fetching suspect: {suspect_url}")
        sus_text, sus_html, sus_resources = await fetch_all_from_site(
            browser, suspect_url, "screens/suspect.png"
        )

        print(f"\n📥 Fetching official: {official_url}")
        off_text, off_html, off_resources = await fetch_all_from_site(
            browser, official_url, "screens/official_1.png"
        )

        # ── One-time checks (SSL, Domain, Favicon) ──
        from domain_check_ssl import ssl_risk_score
        ssl_risk = ssl_risk_score(suspect_url)["score"]

        from secondry.domain_analysis import analyze_domain
        import tldextract
        brand = tldextract.extract(official_url).domain
        domain_risk = analyze_domain(suspect_url, brand)["domain_risk_score"]

        sus_fav = await fetch_favicon(browser, suspect_url)
        off_fav = await fetch_favicon(browser, official_url)
        from favicon_detaction import compare_favicon_images
        favicon_sim, fav_details = compare_favicon_images(off_fav, sus_fav)

        await browser.close()

    print("\n  Browser closed. Scoring results...\n")

    # ── Scoring ──

    # 1. Content text risk (use boilerplate-stripped text)
    from content_analysis import content_phishing_score, clean_text_from_html

    clean_off = clean_text_from_html(off_html)
    clean_sus = clean_text_from_html(sus_html)

    if clean_off.strip() and clean_sus.strip():
        content_result = content_phishing_score(clean_off, clean_sus)
        content_risk = content_result["score"]
    else:
        content_risk = 0.0

    # 2. Screenshot similarity
    from screenshot_check_2 import image_similarity

    img1_path = "screens/official_1.png"
    img2_path = "screens/suspect.png"
    screenshot_score = round(image_similarity(img1_path, img2_path), 3) if os.path.exists(img1_path) and os.path.exists(img2_path) else 0.0

    # 3. HTML structure match
    from html_match import strip_content, get_css_attrs
    from difflib import SequenceMatcher

    html_score = SequenceMatcher(None, strip_content(off_html), strip_content(sus_html)).ratio() * 100
    css1 = get_css_attrs(off_html)
    css2 = get_css_attrs(sus_html)
    css_score = (len(css1 & css2) / len(css1 | css2) * 100) if (css1 | css2) else 0
    html_overall = round((html_score + css_score) / 2, 1)

    # 4. Resource clone score
    shared = off_resources & sus_resources
    clone_score = round(len(shared) / len(off_resources), 3) if off_resources else 0.0

    # 5. Entity copy score
    from page_clean import entity_copy_score

    entity_result = entity_copy_score(off_text, sus_text)
    entity_score = entity_result["score"]

    # ── PRINT RESULTS ──
    print("\n\n")
    print("=" * 80)
    print(f"  COMPARISON RESULTS")
    print(f"  Official : {official_url}")
    print(f"  Suspect  : {suspect_url}")
    print("=" * 80)

    # One-time scores (other risk)
    print(f"\n  (Other Risk) ──")
    print(f"    SSL Risk Score       : {ssl_risk}")
    print(f"    Domain Risk Score    : {domain_risk}")

    # Copy detection scores
    print(f"\n  (Copy Detection) ──")
    print(f"    Content Text Risk    : {content_risk}")
    print(f"    Screenshot Score     : {screenshot_score}")
    print(f"    HTML Structure       : {html_overall}%")
    print(f"    Resource Clone Score : {clone_score}")
    print(f"    Entity Copy Score    : {entity_score}")
    print(f"    Favicon Similarity   : {favicon_sim}")
    if fav_details and "note" not in fav_details:
        print(f"      Hash Score         : {fav_details.get('hash_score', '-')}")
        print(f"      Color Score        : {fav_details.get('color_score', '-')}")
        print(f"      SSIM Score         : {fav_details.get('ssim_score', '-')}")
    elif fav_details.get("note"):
        print(f"      Note               : {fav_details['note']}")

    print("\n" + "=" * 80)

    # ── FINAL WEIGHTED SCORE ──
    final_score = round((
        content_risk     * 0.17  +   # 17%
        screenshot_score * 0.18  +   # 18%
        (html_overall/100) * 0.15 +  # 15%
        clone_score      * 0.15  +   # 15%
        entity_score     * 0.10  +   # 10%
        ssl_risk         * 0.08  +   # 8%
        domain_risk      * 0.085 +   # 8.5%
        favicon_sim      * 0.085     # 8.5%
    ) * 100, 2)

    breakdown = [
        {"name": "Content Text Risk",  "score": round(content_risk * 100, 1),       "weight": 17},
        {"name": "Screenshot Match",   "score": round(screenshot_score * 100, 1),   "weight": 18},
        {"name": "HTML Structure",     "score": round(html_overall, 1),             "weight": 15},
        {"name": "Resource Clone",     "score": round(clone_score * 100, 1),        "weight": 15},
        {"name": "Entity Copy",        "score": round(entity_score * 100, 1),       "weight": 10},
        {"name": "SSL Risk",           "score": round(ssl_risk * 100, 1),           "weight": 8},
        {"name": "Domain Risk",        "score": round(domain_risk * 100, 1),        "weight": 8.5},
        {"name": "Favicon Similarity", "score": round(favicon_sim * 100, 1),        "weight": 8.5},
    ]

    print(f"\n  🎯 FINAL CLONE DETECTION SCORE: {final_score}%")
    print("=" * 80)

    return {
        "ssl_risk": ssl_risk,
        "domain_risk": domain_risk,
        "favicon_sim": favicon_sim,
        "final_score": final_score,
        "breakdown": breakdown,
        "pages": [{
            "official": official_url,
            "content_risk": content_risk,
            "screenshot": screenshot_score,
            "html": html_overall,
            "clone_score": clone_score,
            "org_score": entity_score,
        }],
    }


if __name__ == "__main__":
    official = "https://softwingz.com/"
    suspect  = "https://atinfotech.com/"

    asyncio.run(async_main(suspect, official))
