# Website Clone Detection System

A tool that detects whether a website is a phishing clone of another website. It compares two websites across multiple parameters — text content, visual appearance, HTML code structure, SSL certificates, favicons, domain name patterns, and third-party resources — and gives a final risk score.

Built with Python, Flask, and several AI/ML models running locally.

---

## What This Project Does

You give it two URLs:
- The **official** website (e.g., `hdfc.com`)
- A **suspect** website (e.g., `hdfc-secure-login.xyz`)

The system opens both websites using a real browser (Playwright), scrapes their content, takes screenshots, and runs 8 different checks to determine how likely it is that the suspect site is a clone.

There are two modes:
- **App 1** (`app.py`, port 5000) — Crawls all pages of both sites and compares every combination. Slower but more thorough.
- **App 2** (`app2.py`, port 5001) — Just compares the two exact URLs you provide. Faster.

Both apps have login/registration and a web-based interface.

---

## How Detection Works

The final score is a weighted combination of 8 checks:

| Check | What it does | Weight |
|-------|-------------|--------|
| Content Analysis | Finds similar sentences using SentenceTransformer, then asks an LLM (qwen2.5 via Ollama) whether each match is legitimately similar or actually copied | 17% |
| Screenshot Match | Takes full-page screenshots and compares them using Facebook's DINOv2 vision model | 18% |
| HTML Structure | Strips all text from the HTML and compares just the tag structure using SequenceMatcher, plus checks CSS property overlap | 15% |
| Resource Clone | Monitors which third-party domains each site loads (ignoring common ones like Google, Cloudflare). If both sites call the same unusual external services, that's suspicious | 15% |
| Entity Copy | Uses SpaCy NLP to extract names, companies, and product names from both sites. If the suspect site mentions the same unique names as the official site, it's likely copied | 10% |
| SSL Certificate | Checks the suspect site's SSL cert — is it DV (free, anyone can get) or OV/EV (verified company)? Is it new or expiring? No HTTPS at all? | 8% |
| Domain Analysis | Checks if the suspect URL contains the official brand name in a suspicious way (e.g., `microsoft-login.xyz`), and if it uses a sketchy TLD like `.tk` or `.xyz` | 8.5% |
| Favicon Match | Downloads both site favicons via Google's API and compares them using perceptual hashing, color histograms, and SSIM | 8.5% |

---

## Tech Used

- **Backend:** Python, Flask
- **Browser Automation:** Playwright (handles JavaScript-rendered pages)
- **NLP:** SpaCy (`en_core_web_trf`), SentenceTransformers (`all-MiniLM-L6-v2`)
- **Vision:** Facebook DINOv2 (`dinov2-base`) for screenshot comparison
- **LLM:** Ollama running qwen2.5:7b locally — decides if matched content is generic or actually stolen
- **HTML Parsing:** BeautifulSoup, lxml
- **Domain Parsing:** tldextract, rapidfuzz
- **SSL:** Python's built-in ssl and socket modules
- **Auth:** Werkzeug password hashing

Everything runs locally. No external APIs or cloud services needed (except Google's public favicon endpoint).

---

## Project Structure

```
app.py                       — Flask app (multi-page crawler mode)
app2.py                      — Flask app (direct link comparison)
run_all_3.py                 — Runs all 8 checks for app.py (loops through pages)
run_all_2.py                 — Runs all 8 checks for app2.py (single pair)

content_analysis.py          — Sentence matching + LLM verification
screenshot_check_2.py        — DINOv2 screenshot comparison
html_match.py                — HTML structure and CSS comparison
resource_clone_check.py      — Third-party domain overlap
page_clean.py                — Named entity extraction and comparison
domain_check_ssl.py          — SSL certificate analysis
favicon_detaction.py         — Favicon comparison (hash + color + SSIM)
check_possible_pages.py      — Sitemap parser + web crawler

secondry/
  domain_analysis.py         — Domain name pattern checks

templates/  templates2/      — HTML pages for both apps
static/     static2/         — CSS and JS for both apps
```

---

## Setup

You'll need Python 3.10+, Google Chrome, and Ollama installed.

```bash
# Clone
git clone https://github.com/darshil084/Website-Clone-Detaction-System.git
cd Website-Clone-Detaction-System

# Virtual environment
python -m venv myenv
myenv\Scripts\activate

# Install packages
pip install -r requirements.txt

# Playwright needs a browser
playwright install chromium

# SpaCy transformer model
python -m spacy download en_core_web_trf

# Pull the LLM model
ollama pull qwen2.5:7b
```

---

## Running

Make sure Ollama is running (`ollama serve`), then:

```bash
# Multi-page crawler mode (port 5000)
python app.py

# Direct comparison mode (port 5001)
python app2.py
```

Open `http://localhost:5000` or `http://localhost:5001`, create an account, and start scanning.

---

## Interpreting Results

| Score | Meaning |
|-------|---------|
| 0–25% | Probably not a clone |
| 25–50% | Some similarities, worth investigating |
| 50–75% | Significant overlap, likely copied |
| 75–100% | Almost certainly a clone |

---

## License

MIT
