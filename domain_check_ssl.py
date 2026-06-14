import ssl
import socket
import logging
from datetime import datetime, timezone
from urllib.parse import urlparse

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)


def get_ssl_certificate_info(url):
    """Connect to the site and return (cert_dict, tls_version, error_string)."""

    # Handle missing scheme
    if not url.startswith("http://") and not url.startswith("https://"):
        url = "https://" + url

    parsed = urlparse(url)

    if parsed.scheme != "https":
        return None, None, "Website does not use HTTPS"

    hostname = parsed.hostname
    port = parsed.port or 443

    try:
        context = ssl.create_default_context()
        with socket.create_connection((hostname, port), timeout=10) as sock:
            with context.wrap_socket(sock, server_hostname=hostname) as ssock:
                cert = ssock.getpeercert()
                tls_version = ssock.version()  # e.g. "TLSv1.3"
        return cert, tls_version, None

    except socket.timeout:
        return None, None, "Connection timed out"
    except ssl.SSLCertVerificationError as e:
        return None, None, f"Certificate verification failed: {e}"
    except socket.gaierror:
        return None, None, "DNS resolution failed"
    except ConnectionRefusedError:
        return None, None, "Connection refused"
    except Exception as e:
        return None, None, f"SSL error: {e}"


def get_cert_dates(cert):
    """Return (age_days, days_until_expiry) from the certificate, or (None, None)."""
    if not cert:
        return None, None

    now = datetime.now(timezone.utc)
    age_days = None
    days_to_expiry = None

    not_before = cert.get("notBefore")
    if not_before:
        start = datetime.strptime(not_before, "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)
        age_days = (now - start).days

    not_after = cert.get("notAfter")
    if not_after:
        end = datetime.strptime(not_after, "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)
        days_to_expiry = (end - now).days

    return age_days, days_to_expiry


def get_cert_type(cert):
    """Check if cert is DV, OV, or EV based on subject fields."""
    if not cert:
        return "DV"
    subject = cert.get("subject", ())
    for field in subject:
        for key, value in field:
            if key == "organizationName" and value:
                return "OV/EV"
    return "DV"


def ssl_risk_score(url):
    """
    Return a dict with:
      score   : 0.0 (safe) to 1.0 (dangerous)
      reasons : list of strings explaining the score
      details : extra info (age, expiry, tls_version, issuer, cert_type)
    """
    cert, tls_version, error = get_ssl_certificate_info(url)

    result = {
        "score": 0.0,
        "reasons": [],
        "details": {
            "cert_age_days": None,
            "days_to_expiry": None,
            "tls_version": tls_version,
            "issuer": None,
            "cert_type": None,
        },
    }

    # --- No HTTPS at all ---
    if error == "Website does not use HTTPS":
        result["score"] = 1.0
        result["reasons"].append("Site does not use HTTPS")
        return result

    # --- Other connection/SSL errors ---
    if error:
        result["score"] = 0.8
        result["reasons"].append(error)
        return result

    # --- Issuer info ---
    issuer_parts = cert.get("issuer", ())
    issuer_name = ""
    for field in issuer_parts:
        for key, value in field:
            if key == "organizationName":
                issuer_name = value
                break
    result["details"]["issuer"] = issuer_name or "Unknown"

    # --- Certificate age & expiry ---
    age_days, days_to_expiry = get_cert_dates(cert)
    result["details"]["cert_age_days"] = age_days
    result["details"]["days_to_expiry"] = days_to_expiry

    # --- Cert type check ---
    cert_type = get_cert_type(cert)
    result["details"]["cert_type"] = cert_type

    # OV/EV = trusted, skip detailed checks
    if cert_type == "OV/EV":
        result["score"] = 0.05
        result["reasons"].append(f"{cert_type} certificate (organization verified)")
        return result

    # --- DV cert: run all checks ---
    score = 0.0

    # Expiry checks (most critical)
    if days_to_expiry is not None:
        if days_to_expiry < 0:
            score += 0.9
            result["reasons"].append(f"Certificate EXPIRED {abs(days_to_expiry)} days ago")
        elif days_to_expiry < 7:
            score += 0.15
            result["reasons"].append(f"Certificate expires in {days_to_expiry} days")
        elif days_to_expiry < 30:
            score += 0.15
            result["reasons"].append(f"Certificate expires soon ({days_to_expiry} days)")

    # Age checks
    if age_days is not None:
        if age_days < 30:
            score += 0.15
            result["reasons"].append(f"Certificate is very new ({age_days} days old)")
        elif age_days < 180:
            score += 0.12
            result["reasons"].append(f"Certificate is fairly new ({age_days} days old)")
    else:
        score += 0.1
        result["reasons"].append("Certificate age could not be determined")



    # DV cert penalty
    score += 0.1
    result["reasons"].append("DV certificate (no organization verification)")

    # Cap the score at 1.0
    result["score"] = min(round(score, 2), 1.0)

    return result


# ---------- Main ----------
if __name__ == "__main__":
    url = "https://www.hdfc.bank.in/"

    result = ssl_risk_score(url)

    print(f"URL          : {url}")
    print(f"Risk Score   : {result['score']}")
    print(f"TLS Version  : {result['details']['tls_version']}")
    print(f"Issuer       : {result['details']['issuer']}")
    print(f"Cert Age     : {result['details']['cert_age_days']} days")
    print(f"Days to Expiry: {result['details']['days_to_expiry']} days")
    print("Reasons      :")
    for r in result["reasons"]:
        print(f"  - {r}")
