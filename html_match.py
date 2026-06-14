from playwright.sync_api import sync_playwright
from bs4 import BeautifulSoup
from difflib import SequenceMatcher
import re


def get_page(url, wait=15000):
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=False, slow_mo=100,
            args=["--disable-blink-features=AutomationControlled"]
        )
        page = browser.new_page(viewport={"width": 1366, "height": 768})
        page.goto(url, timeout=60000)
        page.wait_for_load_state("domcontentloaded")
        page.wait_for_timeout(wait)
        html = page.content()
        browser.close()
    return html


def strip_content(html):
    """Remove text content, keep only HTML structure (tags + attributes)."""
    from bs4 import NavigableString
    soup = BeautifulSoup(html, "lxml")
    for text_node in list(soup.find_all(string=True)):
        text_node.extract()
    return str(soup)


def get_css_attrs(html):
    """Extract all CSS property names from inline styles and <style> blocks."""
    soup = BeautifulSoup(html, "lxml")
    props = set()
    # from inline styles
    for tag in soup.find_all(style=True):
        for pair in tag["style"].split(";"):
            name = pair.split(":")[0].strip().lower()
            if name:
                props.add(name)
    # from <style> blocks
    for style in soup.find_all("style"):
        text = style.get_text()
        for match in re.findall(r"([\w-]+)\s*:", text):
            props.add(match.lower())
    return props


def compare_sites(url1, url2, wait=15000):
    print(f"Fetching: {url1}")
    html1 = get_page(url1, wait)
    print(f"Fetching: {url2}")
    html2 = get_page(url2, wait)

    # --- HTML Structure (SequenceMatcher) ---
    struct1 = strip_content(html1)
    struct2 = strip_content(html2)

    html_score = SequenceMatcher(None, struct1, struct2).ratio() * 100
    print(f"\n  HTML Structure — {html_score:.1f}% match (via SequenceMatcher)")

    # --- CSS Attributes ---
    css1 = get_css_attrs(html1)
    css2 = get_css_attrs(html2)
    shared = css1 & css2
    only1 = css1 - css2
    only2 = css2 - css1
    css_score = (len(shared) / len(css1 | css2) * 100) if (css1 | css2) else 0

    print(f"\n  CSS Attributes — {css_score:.1f}% match ({len(shared)} shared)")
    if shared:
        print(f"    ✅ Shared: {sorted(shared)[:15]}")
    if only1:
        print(f"    ❌ Only Site1: {sorted(only1)[:10]}")
    if only2:
        print(f"    ❌ Only Site2: {sorted(only2)[:10]}")

    overall = (html_score + css_score) / 2
    print(f"\n{'=' * 50}")
    print(f"  OVERALL: {overall:.1f}%")
    if overall > 80:   print("  VERDICT: CODE COPIED")
    elif overall > 60: print("  VERDICT: LIKELY COPIED")
    elif overall > 40: print("  VERDICT: PARTIALLY SIMILAR")
    else:              print("  VERDICT: DIFFERENT CODEBASES")
    print(f"{'=' * 50}")
    return overall


if __name__ == "__main__":
    official = "https://prmovies.productions/"
    suspect = "https://yomovies.pizza/"
    compare_sites(official, suspect)
