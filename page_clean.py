from bs4 import BeautifulSoup
import re
import spacy
from playwright.sync_api import sync_playwright


# Load NLP model
nlp = spacy.load("en_core_web_trf")


def fetch_html(url: str) -> str:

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

        html = page.content()

        browser.close()

        return html


def clean_html_for_ner(html: str) -> str:

    soup = BeautifulSoup(html, "html.parser")

    for tag in soup(["script", "style", "noscript", "footer", "header", "nav"]):
        tag.decompose()

    text = soup.get_text(separator=" ", strip=True)
    text = re.sub(r"\s+", " ", text)

    return text


def extract_entities(text: str):

    doc = nlp(text)

    entities = set()

    for ent in doc.ents:
        if ent.label_ in ("PERSON", "ORG", "PRODUCT", "WORK_OF_ART"):
            entities.add(ent.text.strip())

    return entities


def entity_copy_score(text_official: str, text_suspect: str):

    ents_official = set(e.lower() for e in extract_entities(text_official))
    ents_suspect  = set(e.lower() for e in extract_entities(text_suspect))

    if not ents_official:
        return {
            "score": 0.0,
            "official_entities": [],
            "suspect_entities": [],
            "copied_entities": [],
        }

    copied = ents_official & ents_suspect
    score = round(len(copied) / len(ents_official), 3)

    return {
        "score": score,
        "official_entities": sorted(ents_official),
        "suspect_entities": sorted(ents_suspect),
        "copied_entities": sorted(copied),
    }


if __name__ == "__main__":

    official = "https://yomovies.pet/"
    suspect = "https://prmovies.pizza/"

    html1 = fetch_html(official)
    html2 = fetch_html(suspect)

    text1 = clean_html_for_ner(html1)
    text2 = clean_html_for_ner(html2)

    result = entity_copy_score(text1, text2)

    print(f"\n  🎯 Entity Copy Score: {result['score']}")
    if result["copied_entities"]:
        print(f"  ⚠️ Copied: {result['copied_entities']}")
