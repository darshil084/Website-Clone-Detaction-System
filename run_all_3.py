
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
        await page.wait_for_timeout(15000)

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
#  MAIN
# =============================================

async def async_main(suspect_url, official_urls, onetime_scores=None):

    all_results = []

    print("=" * 60)
    print("  Opening ONE browser, fetching suspect ONCE...")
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

        # ── Fetch SUSPECT data once ──
        print(f"\n📥 Fetching suspect: {suspect_url}")
        sus_text, sus_html, sus_resources = await fetch_all_from_site(
            browser, suspect_url, "screens/suspect.png"
        )
        sus_fav = await fetch_favicon(browser, suspect_url)

        # ── One-time checks (SSL, Domain, Favicon) ──
        if onetime_scores:
            ssl_risk = onetime_scores["ssl_risk"]
            domain_risk = onetime_scores["domain_risk"]
            favicon_sim = onetime_scores["favicon_sim"]
            fav_details = onetime_scores.get("fav_details", {})
        else:
            from domain_check_ssl import ssl_risk_score
            ssl_risk = ssl_risk_score(suspect_url)["score"]

            from secondry.domain_analysis import analyze_domain
            import tldextract
            brand = tldextract.extract(official_urls[0]).domain
            domain_risk = analyze_domain(suspect_url, brand)["domain_risk_score"]

            off_fav = await fetch_favicon(browser, official_urls[0])
            from favicon_detaction import compare_favicon_images
            favicon_sim, fav_details = compare_favicon_images(off_fav, sus_fav)

        # ── Loop through each official ──
        for i, off_url in enumerate(official_urls, 1):
            print(f"\n📥 Fetching official {i}/{len(official_urls)}: {off_url}")
            off_text, off_html, off_resources = await fetch_all_from_site(
                browser, off_url, f"screens/official_{i}.png"
            )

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

            img1_path = f"screens/official_{i}.png"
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

            org_result = entity_copy_score(off_text, sus_text)
            org_score = org_result["score"]

            # Store result
            all_results.append({
                "official": off_url,
                "content_risk": content_risk,
                "screenshot": screenshot_score,
                "html": html_overall,
                "clone_score": clone_score,
                "org_score": org_score,
            })

        await browser.close()

    # ── PRINT ALL RESULTS AT END ──
    print("\n\n")
    print("=" * 80)
    print(f"  COMPARISON RESULTS FOR SUSPECT: {suspect_url}")
    print("=" * 80)

    # One-time scores (printed once)
    print(f"\n  (Suspect Site) ──")
    print(f"    SSL Risk Score       : {ssl_risk}")
    print(f"    Domain Risk Score    : {domain_risk}")
    print(f"    Favicon Similarity   : {favicon_sim}")
    if fav_details and "note" not in fav_details:
        print(f"      Hash Score         : {fav_details.get('hash_score', '-')}")
        print(f"      Color Score        : {fav_details.get('color_score', '-')}")
        print(f"      SSIM Score         : {fav_details.get('ssim_score', '-')}")
    elif fav_details.get("note"):
        print(f"      Note               : {fav_details['note']}")

    # Per-official-page scores
    for i, r in enumerate(all_results, 1):
        print(f"\n  --- Official Link {i}: {r['official']} ---")
        print(f"    Content Text Risk    : {r['content_risk']}")
        print(f"    Screenshot Score     : {r['screenshot']}")
        print(f"    HTML Structure       : {r['html']}%")
        print(f"    Resource Clone Score : {r['clone_score']}")
        print(f"    Org Copy Score    : {r['org_score']}")

    print("\n" + "=" * 80)

    # ── FINAL WEIGHTED SCORE ──
    # Average per-page scores across all official pages
    n = len(all_results)
    avg_content   = sum(r["content_risk"] for r in all_results) / n if n else 0
    avg_screenshot = sum(r["screenshot"] for r in all_results) / n if n else 0
    avg_html      = sum(r["html"] for r in all_results) / n / 100 if n else 0  # html is 0-100, convert to 0-1
    avg_clone     = sum(r["clone_score"] for r in all_results) / n if n else 0
    avg_org    = sum(r["org_score"] for r in all_results) / n if n else 0

    # Weighted final score (all weights add to 100%)
    final_score = round((
        avg_content    * 0.17  +   # 17%
        avg_screenshot * 0.18  +   # 18%
        avg_html       * 0.15  +   # 15%
        avg_clone      * 0.15  +   # 15%
        avg_org     * 0.10  +   # 10%
        ssl_risk       * 0.08  +   # 8%
        domain_risk    * 0.085 +   # 8.5%
        favicon_sim    * 0.085     # 8.5%
    ) * 100, 2)

    # Breakdown: each parameter's weighted contribution (as %)
    # Per-page breakdown (only per-page averaged scores, NOT one-time domain scores)
    breakdown = [
        {"name": "Content Text Risk",  "score": round(avg_content * 100, 1),    "weight": 17},
        {"name": "Screenshot Match",   "score": round(avg_screenshot * 100, 1), "weight": 18},
        {"name": "HTML Structure",     "score": round(avg_html * 100, 1),       "weight": 15},
        {"name": "Resource Clone",     "score": round(avg_clone * 100, 1),      "weight": 15},
        {"name": "Org Copy",        "score": round(avg_org * 100, 1),     "weight": 10},
    ]

    print(f"\n  🎯 FINAL MATCH SCORE: {final_score}%")
    print("=" * 80)

    return {
        "ssl_risk": ssl_risk,
        "domain_risk": domain_risk,
        "favicon_sim": favicon_sim,
        "final_score": final_score,
        "breakdown": breakdown,
        "pages": all_results,
    }


if __name__ == "__main__":
    from check_possible_pages import find_all_pages

    official = "https://softwingz.com/"
    suspect  = "https://atinfotech.com/"

    print(f"\n🔍 Finding all pages for OFFICIAL: {official}\n")
    official_pages = asyncio.run(find_all_pages(official))
    officials = sorted(official_pages)

    print(f"\n✅ Found {len(officials)} official pages. Starting comparisons...\n")
    asyncio.run(async_main(suspect, officials))
