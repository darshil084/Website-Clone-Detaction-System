from playwright.sync_api import sync_playwright
from PIL import Image
from transformers import AutoImageProcessor, AutoModel
import torch
import os


device = "cuda" if torch.cuda.is_available() else "cpu"

processor = AutoImageProcessor.from_pretrained("facebook/dinov2-base")
model = AutoModel.from_pretrained("facebook/dinov2-base").to(device)
model.eval()


def take_screenshot(url, filename):

    with sync_playwright() as p:

        browser = p.chromium.launch(
        headless=False,
        slow_mo=100,
        args=["--disable-blink-features=AutomationControlled"]
        )



        page = browser.new_page(
            viewport={"width": 1366, "height": 768}
        )

        page.goto(url, timeout=60000)

        page.wait_for_load_state("domcontentloaded")
        page.wait_for_timeout(15000)

        # Scroll full page to trigger lazy-loaded JS content
        page.evaluate("""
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
        page.wait_for_timeout(2000)

        page.screenshot(
            path=filename,
            full_page=True
        )

        browser.close()


def show_screenshots(img1_path, img2_path):

    img1 = Image.open(img1_path)
    img2 = Image.open(img2_path)

    img1.show(title="Official Website")
    img2.show(title="Suspect Website")


def image_similarity(img1_path, img2_path):

    img1 = Image.open(img1_path).convert("RGB")
    img2 = Image.open(img2_path).convert("RGB")

    # Resize both to same fixed size for fair comparison
    #target_size = (512, 512)
    #img1 = img1.resize(target_size, Image.LANCZOS)
    #img2 = img2.resize(target_size, Image.LANCZOS)

    inputs1 = processor(images=img1, return_tensors="pt").to(device)
    inputs2 = processor(images=img2, return_tensors="pt").to(device)

    with torch.no_grad():
        # DINOv2 outputs last_hidden_state and pooler_output
        # Use CLS token (first token) as the image representation
        feat1 = model(**inputs1).last_hidden_state[:, 0, :]  # CLS token
        feat2 = model(**inputs2).last_hidden_state[:, 0, :]  # CLS token

    # Normalize embeddings
    feat1 = feat1 / feat1.norm(dim=-1, keepdim=True)
    feat2 = feat2 / feat2.norm(dim=-1, keepdim=True)

    sim = torch.nn.functional.cosine_similarity(feat1, feat2)

    return sim.item()



if __name__ == "__main__":

    official = "https://softwingz.com/"
    suspect = "https://atinfotech.com/"   

    os.makedirs("screens", exist_ok=True)

    img1 = "screens/original.png"
    img2 = "screens/suspect.png"

    print("Taking screenshots...")

    take_screenshot(official, img1)
    take_screenshot(suspect, img2)

    print("Opening screenshots...")

    show_screenshots(img1, img2)

    print("Calculating similarity (DINOv2)...")

    score = image_similarity(img1, img2)

    print("\nScreenshot similarity:", round(score, 3))

    if score > 0.85:
        print("Very high visual similarity (possible clone)")

    elif score > 0.6:
        print("Moderate similarity")

    else:
        print("Looks visually different")
