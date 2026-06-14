from playwright.sync_api import sync_playwright
from urllib.parse import urlparse
from PIL import Image
import imagehash
from io import BytesIO
import numpy as np
import matplotlib.pyplot as plt


# ── Hash of Google's default "globe" favicon ──
# Used to detect when a site has no real favicon
DEFAULT_FAVICON_HASH = None  # Will be set on first run


def _get_default_hash():
    """Fetch Google's default favicon hash (no domain = default icon)."""
    global DEFAULT_FAVICON_HASH
    if DEFAULT_FAVICON_HASH is not None:
        return DEFAULT_FAVICON_HASH
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            resp = page.goto(
                "https://www.google.com/s2/favicons?domain=thissitedoesnotexist99999.com&sz=128",
                timeout=15000,
            )
            img = Image.open(BytesIO(resp.body())).convert("RGB")
            DEFAULT_FAVICON_HASH = imagehash.phash(img)
            browser.close()
    except:
        DEFAULT_FAVICON_HASH = None
    return DEFAULT_FAVICON_HASH


def fetch_html(url):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            )
        )
        page.goto(url, timeout=60000)
        page.wait_for_load_state("domcontentloaded")
        page.wait_for_timeout(3000)
        html = page.content()
        browser.close()
        return html


def get_favicon_url(url):
    """Get favicon URL using Google Favicon API — now at 128px."""
    parsed = urlparse(url)
    domain = parsed.netloc or parsed.path
    return f"https://www.google.com/s2/favicons?domain={domain}&sz=128"


def screenshot_favicon(favicon_url):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        response = page.goto(favicon_url, timeout=30000)
        img_bytes = response.body()
        browser.close()
        return Image.open(BytesIO(img_bytes)).convert("RGB")


def is_default_favicon(img):
    """Check if this favicon is the Google default icon."""
    default_h = _get_default_hash()
    if default_h is None:
        return False
    h = imagehash.phash(img)
    diff = h - default_h
    return diff <= 3  # very close to default = treat as default


# ─────────────────────────────────────────
#  MATCHING FUNCTIONS 
# ─────────────────────────────────────────

def multi_hash_similarity(img1, img2):
    """Average similarity from phash, dhash, and average_hash."""
    scores = []
    for hash_fn in [imagehash.phash, imagehash.dhash, imagehash.average_hash]:
        h1 = hash_fn(img1)
        h2 = hash_fn(img2)
        sim = 1 - ((h1 - h2) / 64)
        scores.append(max(sim, 0))
    return round(sum(scores) / len(scores), 3)


def color_histogram_similarity(img1, img2):
    """Compare color distributions using histogram intersection."""
    # Resize to same size
    size = (64, 64)
    img1 = img1.resize(size)
    img2 = img2.resize(size)

    hist1 = np.array(img1.histogram(), dtype=np.float32)
    hist2 = np.array(img2.histogram(), dtype=np.float32)

    # Normalize
    hist1 = hist1 / (hist1.sum() + 1e-8)
    hist2 = hist2 / (hist2.sum() + 1e-8)

    # Histogram intersection (0 to 1)
    sim = np.minimum(hist1, hist2).sum()
    return round(float(sim), 3)


def ssim_similarity(img1, img2):
    """Simple SSIM-like structural comparison using numpy."""
    size = (64, 64)
    a = np.array(img1.resize(size).convert("L"), dtype=np.float32)
    b = np.array(img2.resize(size).convert("L"), dtype=np.float32)

    mu_a = a.mean()
    mu_b = b.mean()
    sig_a = a.std()
    sig_b = b.std()
    sig_ab = ((a - mu_a) * (b - mu_b)).mean()

    C1 = (0.01 * 255) ** 2
    C2 = (0.03 * 255) ** 2

    ssim = ((2 * mu_a * mu_b + C1) * (2 * sig_ab + C2)) / \
           ((mu_a ** 2 + mu_b ** 2 + C1) * (sig_a ** 2 + sig_b ** 2 + C2))

    return round(float(max(ssim, 0)), 3)


# ─────────────────────────────────────────
#  MAIN COMPARE FUNCTION
# ─────────────────────────────────────────

def compare_favicons(url1, url2):
    """
    Compare two favicons with multiple methods.
    Returns: (final_score, img1, img2, details_dict)
    """
    favicon_url1 = get_favicon_url(url1)
    favicon_url2 = get_favicon_url(url2)

    print("Favicon URL 1:", favicon_url1)
    print("Favicon URL 2:", favicon_url2)

    try:
        img1 = screenshot_favicon(favicon_url1)
        img2 = screenshot_favicon(favicon_url2)
    except Exception as e:
        print("Favicon error:", e)
        return 0.0, None, None, {}

    # Check if either is the Google default favicon
    d1 = is_default_favicon(img1)
    d2 = is_default_favicon(img2)

    if d1 and d2:
        print("⚠️ Both sites have default/missing favicons — skipping comparison")
        return 0.0, img1, img2, {"note": "both default"}
    if d1 or d2:
        print("⚠️ One site has default/missing favicon")
        return 0.0, img1, img2, {"note": "one default"}

    # Run all 3 comparisons
    hash_score = multi_hash_similarity(img1, img2)
    color_score = color_histogram_similarity(img1, img2)
    ssim_score = ssim_similarity(img1, img2)

    # Simple average
    final = round((hash_score + color_score + ssim_score) / 3, 3)

    details = {
        "hash_score": hash_score,
        "color_score": color_score,
        "ssim_score": ssim_score,
    }

    return final, img1, img2, details


def compare_favicon_images(img1, img2):
    """
    Compare two already-fetched favicon PIL Images.
    Returns: (final_score, details_dict)
    """
    if img1 is None or img2 is None:
        return 0.0, {}

    d1 = is_default_favicon(img1)
    d2 = is_default_favicon(img2)

    if d1 and d2:
        return 0.0, {"note": "both default"}
    if d1 or d2:
        return 0.0, {"note": "one default"}

    hash_score = multi_hash_similarity(img1, img2)
    color_score = color_histogram_similarity(img1, img2)
    ssim_score = ssim_similarity(img1, img2)

    final = round((hash_score + color_score + ssim_score) / 3, 3)

    details = {
        "hash_score": hash_score,
        "color_score": color_score,
        "ssim_score": ssim_score,
    }

    return final, details


def show_favicons(img1, img2, url1, url2, score):
    """Show both favicons side by side in a popup window."""
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(8, 4))
    ax1.imshow(img1)
    ax1.set_title(urlparse(url1).netloc, fontsize=10)
    ax1.axis("off")
    ax2.imshow(img2)
    ax2.set_title(urlparse(url2).netloc, fontsize=10)
    ax2.axis("off")
    fig.suptitle(f"Favicon Similarity: {score}", fontsize=12, fontweight="bold")
    plt.tight_layout()
    plt.show()


def favicon_risk(sim):
    if sim is None or sim == 0.0:
        return "Favicon not accessible or default"
    elif sim > 0.75:
        return "Almost identical favicon"
    elif sim > 0.55:
        return "Similar favicon"
    else:
        return "Different favicon"


if __name__ == "__main__":

    official = "https://softwingz.com/"
    suspect = "https://atinfotech.com/"

    score, img1, img2, details = compare_favicons(official, suspect)

    reason = favicon_risk(score)

    print(f"\nFavicon Similarity : {score}")
    print(f"  Hash Score       : {details.get('hash_score', '-')}")
    print(f"  Color Score      : {details.get('color_score', '-')}")
    print(f"  SSIM Score       : {details.get('ssim_score', '-')}")
    print(f"Reason: {reason}")

    if img1 and img2:
        show_favicons(img1, img2, official, suspect, score)
