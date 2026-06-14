import re
import json
import requests

from playwright.sync_api import sync_playwright
from bs4 import BeautifulSoup
from sentence_transformers import SentenceTransformer, util
import spacy

OLLAMA_URL = "http://localhost:11434/api/generate"
OLLAMA_MODEL = "qwen2.5:7b"

nlp = spacy.load("en_core_web_trf")


def clean_text_from_html(html):
    """Strip boilerplate (nav, footer) from HTML, return clean text."""
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript", "meta", "link",
                     "nav"]):
        tag.decompose()
    text = soup.get_text(separator=" ", strip=True)
    text = re.sub(r'\s+', ' ', text).strip()
    return text


# ============================
# SENTENCE TRANSFORMER MATCHING
# ============================

st_model = SentenceTransformer("all-MiniLM-L6-v2")


def split_into_sentences(text, min_len=20):
    """Split text into meaningful sentences."""
    raw_sents = re.split(r'[.!?|•►]\s+', text)
    sentences = []
    for s in raw_sents:
        s = s.strip()
        if len(s) >= min_len:
            sentences.append(s)
    return sentences


def find_similar_sentences(text_official, text_suspect, threshold=0.6, top_n=10):
    """Use SentenceTransformer to find semantically similar sentence pairs."""

    sents_off = split_into_sentences(text_official)
    sents_sus = split_into_sentences(text_suspect)

    if not sents_off or not sents_sus:
        return [], 0.0

    embs_off = st_model.encode(sents_off, convert_to_tensor=True)
    embs_sus = st_model.encode(sents_sus, convert_to_tensor=True)

    sim_matrix = util.cos_sim(embs_off, embs_sus)

    matches = []
    for i in range(len(sents_off)):
        best_j = sim_matrix[i].argmax().item()
        score = sim_matrix[i][best_j].item()

        if score >= threshold:
            matches.append({
                "official": sents_off[i][:200],
                "suspect": sents_sus[best_j][:200],
                "score": round(score, 3)
            })

    matches.sort(key=lambda x: x["score"], reverse=True)

    seen_suspect = set()
    unique_matches = []
    for m in matches:
        if m["suspect"] not in seen_suspect:
            seen_suspect.add(m["suspect"])
            unique_matches.append(m)

    top_matches = unique_matches[:top_n]

    best_per_sent = sim_matrix.max(dim=1).values
    overall_sim = best_per_sent.mean().item()

    return top_matches, round(overall_sim, 3)


# ============================
# LLM LEGALITY CHECK (Ollama)
# ============================

def llm_check_legality(pairs):
    """Send matched pairs to qwen2.5:7b via Ollama.
    For each pair, LLM decides if suspect content is legally usable or not.
    Returns a list of verdicts: 'legal' or 'illegal' for each pair.
    """
    if not pairs:
        return []

    # Build prompt with all pairs
    pair_text = ""
    for i, p in enumerate(pairs, 1):
        pair_text += f"Pair {i}:\n"
        pair_text += f"  Official: \"{p['official']}\"\n"
        pair_text += f"  Suspect:  \"{p['suspect']}\"\n\n"

    prompt = f"""You are a content legality analyzer. Below are pairs of sentences from two websites.
The 'Official' sentence is from a legitimate website. The 'Suspect' sentence is from a suspect website.

For each pair, decide if the suspect's content is:
- "legal" — generic phrases, common industry text, standard UI elements,
  contact sections with DIFFERENT addresses/phones/emails,
  independently written content that just happens to be similar,
  common service descriptions (web development, SEO, etc.)
- "illegal" — directly copied word-for-word text, cloned proprietary content,
  same unique company name/brand used, same testimonials,
  same project descriptions, same employee names

RULES:
- Two contact sections with DIFFERENT addresses/phones = ALWAYS "legal"
- Generic service listings (web dev, SEO, UI/UX) = ALWAYS "legal"
- Common footer text (copyright, privacy policy) = ALWAYS "legal"
- Identical or near-identical word-for-word text = ALWAYS "illegal"
- Same unique brand/company name used = ALWAYS "illegal"

{pair_text}

Respond ONLY with a JSON array of verdicts, one per pair. Example: ["legal", "illegal", "legal"]
Do not add any explanation. Just the JSON array."""

    try:
        resp = requests.post(OLLAMA_URL, json={
            "model": OLLAMA_MODEL,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0.1}
        }, timeout=120)

        raw = resp.json().get("response", "").strip()

        # Extract JSON array from response
        start = raw.find("[")
        end = raw.rfind("]") + 1
        if start != -1 and end > start:
            verdicts = json.loads(raw[start:end])
            # Normalize verdicts
            result = []
            for v in verdicts:
                v_lower = str(v).lower().strip()
                if "legal" in v_lower and "illegal" not in v_lower:
                    result.append("legal")
                else:
                    result.append("illegal")
            return result

        print(f"⚠️ LLM returned unexpected format: {raw[:200]}")
        return ["illegal"] * len(pairs)

    except Exception as e:
        print(f"⚠️ LLM call failed: {e}")
        return ["illegal"] * len(pairs)  # default to illegal if LLM fails


# ============================
# MAIN PIPELINE
# ============================

def extract_entities(text):
    """Extract named entities using SpaCy (only personal/unique categories)."""
    doc = nlp(text)
    entities = set()
    for ent in doc.ents:
        if ent.label_ in ("PERSON", "ORG", "PRODUCT", "WORK_OF_ART"):
            entities.add(ent.text.strip())
    return entities


def content_phishing_score(text_official, text_suspect):
    """SentenceTransformer finds pairs → SpaCy filters → LLM decides."""

    if not text_official.strip() or not text_suspect.strip():
        return {"score": 0.0, "reason": "Empty text.", "matches": []}

    matches, overall_sim = find_similar_sentences(text_official, text_suspect)

    # Pre-filter: decide what goes to LLM
    llm_pairs = []
    for m in matches:
        # Identical content = always illegal, skip LLM
        if m["score"] >= 0.95:
            m["llm_verdict"] = "illegal"
            m["shared_entities"] = []
            continue

        off_ents = extract_entities(m["official"])
        sus_ents = extract_entities(m["suspect"])
        shared = off_ents & sus_ents
        m["shared_entities"] = list(shared)

        if shared or m["score"] >= 0.8:
            llm_pairs.append(m)       # send to LLM
        else:
            m["llm_verdict"] = "legal"  # no shared entities + low score = legal

    # Send only filtered pairs to LLM
    if llm_pairs:
        print(f"  🤖 Sending {len(llm_pairs)}/{len(matches)} pairs to LLM (skipped {len(matches) - len(llm_pairs)} generic)...")
        verdicts = llm_check_legality(llm_pairs)
        for idx, m in enumerate(llm_pairs):
            m["llm_verdict"] = verdicts[idx] if idx < len(verdicts) else "illegal"

    # Score = illegal / total
    illegal_count = sum(1 for m in matches if m.get("llm_verdict") == "illegal")
    legal_count = len(matches) - illegal_count

    if matches:
        score = round(illegal_count / len(matches), 3)
    else:
        score = 0.0

    reason = (f"{len(matches)} pairs checked: "
              f"{illegal_count} illegal, {legal_count} legal, score: {score}")

    return {
        "score": score,
        "reason": reason,
        "matches": matches,
        "semantic_similarity": overall_sim,
        "total_matches": len(matches),
        "llm_legal": legal_count,
        "llm_illegal": illegal_count,
    }


# ============================
# FULL PAGE CONTENT SCRAPER
# ============================

async def async_scroll_and_get_text(page):
    """Scroll an already-open async Playwright page to trigger lazy content,
    then return boilerplate-stripped clean text."""

    prev_height = 0
    for _ in range(10):
        curr_height = await page.evaluate("document.body.scrollHeight")
        if curr_height == prev_height:
            break
        await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        await page.wait_for_timeout(1000)
        prev_height = curr_height

    await page.evaluate("window.scrollTo(0, 0)")
    await page.wait_for_timeout(500)

    html = await page.content()
    return clean_text_from_html(html), html


def fetch_page_text(url):
    """Fetch full visible text using same browser setup as screenshot_check.py."""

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

        # Same scroll logic as screenshot_check.py
        page.evaluate("""
            async () => {
                await new Promise((resolve) => {
                    let resolved = false;
                    const done = () => { if (!resolved) { resolved = true; resolve(); } };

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

        html = page.content()
        browser.close()

    return clean_text_from_html(html)


# ============================
# MAIN
# ============================

if __name__ == "__main__":

    official = "https://prmovies.pizza/"
    suspect = "https://yomovies.pet/"

    text1 = fetch_page_text(official)
    text2 = fetch_page_text(suspect)

    result = content_phishing_score(text1, text2)

    print(f"\n  📊 Pairs found: {result['total_matches']}")
    print(f"  🎯 Avg Score: {result['score']}")
    print(f"  📄 Content Match: {result['semantic_similarity']}")
    print(f"  ✅ LLM Legal: {result.get('llm_legal', 0)}")
    print(f"  ❌ LLM Illegal: {result.get('llm_illegal', 0)}")

    for i, m in enumerate(result.get("matches", []), 1):
        verdict = m.get("llm_verdict", "-")
        pair_score = m.get("pair_score", "-")
        icon = "✅" if verdict == "legal" else "❌" if verdict == "illegal" else "⏭️"

        print(f"\n  Pair {i} (sim: {m['score']}) → {icon} LLM: {verdict} | pair_score: {pair_score}")
        print(f"    Official: \"{m['official']}\"")
        print(f"    Suspect:  \"{m['suspect']}\"")
        if m.get("shared_entities"):
            print(f"    ⚠️ Same entities: {m['shared_entities']}")
