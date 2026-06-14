import asyncio
import json
import os
from flask import Flask, render_template, request, jsonify, redirect, session
from werkzeug.security import generate_password_hash, check_password_hash
from check_possible_pages import find_all_pages
from run_all_3 import async_main

app = Flask(__name__)
app.secret_key = "clone-detector-secret-key-2026"

USERS_FILE = os.path.join(os.path.dirname(__file__), "users.json")


def load_users():
    if os.path.exists(USERS_FILE):
        with open(USERS_FILE, "r") as f:
            return json.load(f)
    return {}


def save_users(users):
    with open(USERS_FILE, "w") as f:
        json.dump(users, f)


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        users = load_users()
        if username in users and check_password_hash(users[username], password):
            session["user"] = username
            return redirect("/")
        return render_template("login.html", error="Invalid username or password.")
    return render_template("login.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")
        if not username or not password:
            return render_template("register.html", error="All fields are required.")
        if password != confirm:
            return render_template("register.html", error="Passwords do not match.")
        users = load_users()
        if username in users:
            return render_template("register.html", error="Username already exists.")
        users[username] = generate_password_hash(password)
        save_users(users)
        session["user"] = username
        return redirect("/")
    return render_template("register.html")


@app.route("/logout")
def logout():
    session.pop("user", None)
    return redirect("/login")


@app.route("/")
def home():
    if "user" not in session:
        return redirect("/login")
    return render_template("index.html")


@app.route("/scan", methods=["POST"])
def scan():
    if "user" not in session:
        return jsonify({"error": "Not logged in."}), 401
    data = request.get_json()
    official_url = data.get("official", "")
    suspect_url = data.get("suspect", "")

    if not official_url or not suspect_url:
        return jsonify({"error": "Both URLs are required."})

    try:
        # Find all pages of official site
        official_pages = asyncio.run(find_all_pages(official_url))
        officials = sorted(official_pages)

        if not officials:
            return jsonify({"error": "No pages found for the official site."})

        # Find all pages of suspect site
        suspect_pages = asyncio.run(find_all_pages(suspect_url))
        suspects = sorted(suspect_pages)

        if not suspects:
            return jsonify({"error": "No pages found for the suspect site."})

        # Compute one-time scores ONCE (SSL, Domain, Favicon are per-domain)
        from domain_check_ssl import ssl_risk_score
        ssl_risk = ssl_risk_score(suspect_url)["score"]

        from secondry.domain_analysis import analyze_domain
        import tldextract
        brand = tldextract.extract(official_url).domain
        domain_risk = analyze_domain(suspect_url, brand)["domain_risk_score"]

        # Favicon: fetch both favicons with async playwright
        from run_all_3 import fetch_favicon
        from favicon_detaction import compare_favicon_images

        async def _compute_favicon():
            from playwright.async_api import async_playwright as ap
            async with ap() as p:
                browser = await p.chromium.launch(
                    channel="chrome", headless=False,
                    args=["--disable-blink-features=AutomationControlled",
                          "--window-position=-32000,-32000"]
                )
                sus_fav = await fetch_favicon(browser, suspect_url)
                off_fav = await fetch_favicon(browser, official_url)
                await browser.close()
                return compare_favicon_images(off_fav, sus_fav)

        favicon_sim, fav_details = asyncio.run(_compute_favicon())

        onetime_scores = {
            "ssl_risk": ssl_risk,
            "domain_risk": domain_risk,
            "favicon_sim": favicon_sim,
            "fav_details": fav_details,
        }

        # Run each suspect page one-by-one against ALL official pages
        all_suspect_results = []
        for sus_link in suspects:
            result = asyncio.run(async_main(sus_link, officials, onetime_scores))
            all_suspect_results.append({
                "suspect_url": sus_link,
                "result": result,
            })

        # Compute overall average final_score across all suspect links
        total_final = sum(r["result"]["final_score"] for r in all_suspect_results)
        overall_avg = round(total_final / len(all_suspect_results), 2)

        return jsonify({
            "overall_avg_score": overall_avg,
            "suspect_count": len(suspects),
            "official_count": len(officials),
            "ssl_risk": ssl_risk,
            "domain_risk": domain_risk,
            "favicon_sim": favicon_sim,
            "suspect_results": all_suspect_results,
        })

    except Exception as e:
        return jsonify({"error": str(e)})


if __name__ == "__main__":
    app.run(debug=True)
