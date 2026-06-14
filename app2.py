import asyncio
import json
import os
from flask import Flask, render_template, request, jsonify, redirect, session
from werkzeug.security import generate_password_hash, check_password_hash
from run_all_2 import async_main

app = Flask(__name__, template_folder="templates2", static_folder="static2")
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
        result = asyncio.run(async_main(suspect_url, official_url))

        return jsonify({
            "final_score": result["final_score"],
            "ssl_risk": result["ssl_risk"],
            "domain_risk": result["domain_risk"],
            "favicon_sim": result["favicon_sim"],
            "breakdown": result["breakdown"],
            "pages": result["pages"],
        })

    except Exception as e:
        return jsonify({"error": str(e)})


if __name__ == "__main__":
    app.run(debug=True, port=5001)

