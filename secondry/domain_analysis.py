from urllib.parse import urlparse
import tldextract
from rapidfuzz.distance import Levenshtein

SUSPICIOUS_TLDS = {
    "xyz", "top", "ru", "tk", "ml", "cf", "ga", "gq", "biz"
}

def analyze_domain(url, brand_name):

    brand = brand_name.lower()

    parsed_url = urlparse(url)
    domain_info = tldextract.extract(parsed_url.netloc)

    subdomain = domain_info.subdomain.lower()
    domain = domain_info.domain.lower()
    suffix = domain_info.suffix.lower()

    reasons = []
    score = 0.0

    if brand in domain or brand in subdomain:
        score += 0.35
        reasons.append("Brand name found in domain or subdomain.")



    if subdomain.count('.') >= 1 and brand in subdomain:
        score += 0.15
        reasons.append("Brand name found in multi-level subdomain.")

    tld = suffix.split('.')[-1]
    if tld in SUSPICIOUS_TLDS:
        score += 0.15
        reasons.append(f"Suspicious TLD detected: .{tld}")

    score = min(score, 1.0)

    return {"domain_risk_score": round(score, 3),
        "risk_reasons": reasons,
        "domain_parts": {
            "subdomain": subdomain,
            "domain": domain,
            "tld": suffix
        }
    }

if __name__ == "__main__":
    url = "https://www.microsoft.com/en-in"
    brand = "Microsoft"

    result = analyze_domain(url, brand)

    print(result)
