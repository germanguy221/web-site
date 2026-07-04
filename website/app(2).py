"""
7z Loader - Website & Backend

Ablauf für den Nutzer:
1. Nutzer gibt auf der Website einen Lizenzschlüssel ein.
2. Ist der Key gültig und noch nicht benutzt, kann er einen
   Benutzernamen + Passwort festlegen (Konto wird an den Key gebunden,
   Ablaufdatum wird vom Key übernommen).
3. Danach kann er den Loader herunterladen.

Der Loader (loader.py) selbst fragt beim Start nur noch Benutzername +
Passwort ab (nicht mehr den Lizenzkey direkt) und prüft das über die
API-Endpunkte /api/login und /api/verify-token in diesem Server.

Starten (lokal zum Testen):
    pip install -r requirements.txt
    python app.py
Dann im Browser: http://127.0.0.1:5000

Für den echten Einsatz musst du das auf einem Server hosten (siehe README.md).
"""

import os
import secrets
import hashlib
import hmac
import sqlite3
from datetime import date, datetime, timedelta

from flask import (
    Flask, request, redirect, url_for, session,
    send_file, render_template_string, jsonify, flash
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "licenses.db")
DOWNLOAD_FOLDER = os.path.join(BASE_DIR, "downloads")

# Trag hier deinen echten Discord-Invite-Link ein.
DISCORD_INVITE_URL = "https://discord.gg/DEIN-INVITE-CODE"

# Produkte, die im "Produkte"-Tab zum Download angeboten werden.
# Weitere Produkte einfach als neuen Eintrag hinzufügen und die Datei
# in downloads/ ablegen.
PRODUCTS = [
    {
        "id": "loader",
        "name": "7z Loader",
        "description": "Die Haupt-App zum Starten deiner Tools.",
        "filename": "7zLoader.exe",
    },
]

# WICHTIG: Für den echten Einsatz durch einen eigenen, zufälligen String ersetzen!
app = Flask(__name__)
app.secret_key = "CHANGE-ME-TO-A-RANDOM-SECRET"

SESSION_TOKEN_LIFETIME_DAYS = 30  # wie lange "Angemeldet bleiben"-Tokens gültig sind


# ---------------------------------------------------------------------------
# Datenbank
# ---------------------------------------------------------------------------

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS license_keys (
            key TEXT PRIMARY KEY,
            expiry_date TEXT NOT NULL,
            used INTEGER NOT NULL DEFAULT 0
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            username TEXT PRIMARY KEY,
            password_hash TEXT NOT NULL,
            expiry_date TEXT NOT NULL,
            license_key TEXT NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS sessions (
            token TEXT PRIMARY KEY,
            username TEXT NOT NULL,
            expiry_date TEXT NOT NULL
        )
    """)
    conn.commit()
    conn.close()


# ---------------------------------------------------------------------------
# Passwort-Hashing (Salt + SHA-256; für Produktion ggf. auf bcrypt/argon2 upgraden)
# ---------------------------------------------------------------------------

def hash_password(password: str, salt: str = None) -> str:
    if salt is None:
        salt = secrets.token_hex(16)
    digest = hashlib.sha256((salt + password).encode("utf-8")).hexdigest()
    return f"{salt}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt, _ = stored_hash.split("$")
    except ValueError:
        return False
    return hmac.compare_digest(hash_password(password, salt), stored_hash)


# ---------------------------------------------------------------------------
# HTML-Vorlagen (einfaches, dunkles Design passend zum Loader)
# ---------------------------------------------------------------------------

BASE_STYLE = """
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap" rel="stylesheet">
<style>
    :root {
        --accent: #2f6fed;
        --accent-light: #4d8bff;
        --accent-dark: #173a80;
    }
    * { box-sizing: border-box; }
    body {
        background: radial-gradient(circle at 20% 20%, #101a33 0%, #05070d 60%);
        color: white;
        font-family: 'Inter', 'Segoe UI', -apple-system, Roboto, sans-serif;
        display: flex;
        justify-content: center;
        align-items: center;
        height: 100vh;
        margin: 0;
    }
    .card {
        background-color: #0d1220;
        padding: 40px 36px;
        border-radius: 14px;
        width: 340px;
        border: 1px solid #1c2740;
        box-shadow: 0 20px 60px rgba(0, 0, 0, 0.5);
        animation: fadeIn 0.35s ease;
    }
    @keyframes fadeIn {
        from { opacity: 0; transform: translateY(6px); }
        to { opacity: 1; transform: translateY(0); }
    }
    .logo {
        width: 52px;
        height: 52px;
        border-radius: 50%;
        background: linear-gradient(135deg, var(--accent), var(--accent-dark));
        display: flex;
        align-items: center;
        justify-content: center;
        font-weight: 800;
        font-size: 18px;
        margin: 0 auto 18px auto;
        box-shadow: 0 8px 24px rgba(47, 111, 237, 0.35);
        transition: background 0.2s ease;
    }
    h1 {
        font-size: 17px;
        font-weight: 700;
        text-align: center;
        margin: 0 0 6px 0;
        letter-spacing: 0.3px;
    }
    .subtitle {
        text-align: center;
        color: #6b7280;
        font-size: 12px;
        margin-bottom: 22px;
    }
    input {
        width: 100%;
        padding: 12px 14px;
        margin-bottom: 14px;
        background-color: #11172a;
        border: 1px solid #232b42;
        border-radius: 8px;
        color: white;
        font-size: 13px;
        font-family: inherit;
        transition: border 0.15s ease, background-color 0.15s ease;
    }
    input::placeholder { color: #4b5568; }
    input:focus {
        outline: none;
        border: 1px solid var(--accent);
        background-color: #131a30;
    }
    button {
        width: 100%;
        padding: 12px;
        background: linear-gradient(135deg, var(--accent), var(--accent-dark));
        color: white;
        border: none;
        border-radius: 8px;
        cursor: pointer;
        font-size: 13px;
        font-weight: 600;
        font-family: inherit;
        letter-spacing: 0.3px;
        transition: filter 0.15s ease, transform 0.1s ease, background 0.2s ease;
    }
    button:hover { filter: brightness(1.15); }
    button:active { transform: scale(0.99); }
    .error {
        color: #f87171;
        background: rgba(248, 113, 113, 0.08);
        border: 1px solid rgba(248, 113, 113, 0.25);
        padding: 8px 10px;
        border-radius: 6px;
        font-size: 12px;
        text-align: center;
        margin-bottom: 14px;
    }
    .info { color: #6b7280; font-size: 12px; text-align: center; margin-top: 16px; }
    a { color: var(--accent-light); text-decoration: none; }
    a:hover { text-decoration: underline; }

    /* Theme-Umschalter */
    .theme-switcher {
        position: fixed;
        top: 20px;
        right: 20px;
        display: flex;
        gap: 8px;
        z-index: 10;
    }
    .theme-dot {
        width: 20px;
        height: 20px;
        border-radius: 50%;
        border: 2px solid rgba(255, 255, 255, 0.25);
        cursor: pointer;
        padding: 0;
    }
    .theme-dot:hover { border-color: white; filter: none; }

    /* Tabs (Dashboard) */
    .tabs {
        display: flex;
        gap: 18px;
        margin-bottom: 18px;
        border-bottom: 1px solid #1c2740;
    }
    .tab-btn {
        background: none;
        border: none;
        color: #6b7280;
        padding: 0 0 10px 0;
        font-size: 12px;
        font-weight: 600;
        cursor: pointer;
        border-bottom: 2px solid transparent;
        width: auto;
        border-radius: 0;
    }
    .tab-btn:hover { filter: none; color: white; }
    .tab-btn.active { color: white; border-bottom: 2px solid var(--accent); }
    .tab-content { animation: fadeIn 0.25s ease; }
    .product-row {
        display: flex;
        justify-content: space-between;
        align-items: center;
        padding: 12px 14px;
        background: #11172a;
        border: 1px solid #232b42;
        border-radius: 8px;
        margin-bottom: 10px;
    }
    .product-name { font-size: 13px; font-weight: 600; }
    .product-desc { font-size: 11px; color: #6b7280; margin-top: 2px; }
    .btn-small {
        width: auto;
        padding: 8px 14px;
        border-radius: 6px;
        font-size: 12px;
    }
</style>
<div class="theme-switcher">
    <button class="theme-dot" style="background:#2f6fed" onclick="setTheme('#2f6fed','#4d8bff','#173a80')" title="Blau"></button>
    <button class="theme-dot" style="background:#ed3f3f" onclick="setTheme('#ed3f3f','#ff6b6b','#7a1f1f')" title="Rot"></button>
    <button class="theme-dot" style="background:#22c55e" onclick="setTheme('#22c55e','#4ade80','#14532d')" title="Grün"></button>
    <button class="theme-dot" style="background:#a855f7" onclick="setTheme('#a855f7','#c084fc','#4c1d75')" title="Lila"></button>
</div>
<script>
    function setTheme(accent, light, dark) {
        document.documentElement.style.setProperty('--accent', accent);
        document.documentElement.style.setProperty('--accent-light', light);
        document.documentElement.style.setProperty('--accent-dark', dark);
        localStorage.setItem('siteTheme', JSON.stringify({accent, light, dark}));
    }
    (function () {
        var saved = localStorage.getItem('siteTheme');
        if (saved) {
            var t = JSON.parse(saved);
            document.documentElement.style.setProperty('--accent', t.accent);
            document.documentElement.style.setProperty('--accent-light', t.light);
            document.documentElement.style.setProperty('--accent-dark', t.dark);
        }
    })();
    function showTab(id, btn) {
        document.querySelectorAll('.tab-content').forEach(function (el) { el.style.display = 'none'; });
        document.getElementById('tab-' + id).style.display = 'block';
        document.querySelectorAll('.tab-btn').forEach(function (el) { el.classList.remove('active'); });
        btn.classList.add('active');
    }
</script>
"""

INDEX_TEMPLATE = BASE_STYLE + """
<div class="card">
    <div class="logo">7z</div>
    <h1>Lizenzschlüssel eingeben</h1>
    <div class="subtitle">Zugang zu 7z Loader freischalten</div>
    {% if error %}<div class="error">{{ error }}</div>{% endif %}
    <form method="POST" action="{{ url_for('verify_key') }}">
        <input type="text" name="license_key" placeholder="Lizenzschlüssel" required>
        <button type="submit">WEITER →</button>
    </form>
</div>
"""

REGISTER_TEMPLATE = BASE_STYLE + """
<div class="card">
    <div class="logo">7z</div>
    <h1>Konto erstellen</h1>
    <div class="subtitle">Gültig bis {{ expiry }}</div>
    {% if error %}<div class="error">{{ error }}</div>{% endif %}
    <form method="POST" action="{{ url_for('register') }}">
        <input type="text" name="username" placeholder="Benutzername" required>
        <input type="password" name="password" placeholder="Passwort" required>
        <input type="password" name="confirm_password" placeholder="Passwort bestätigen" required>
        <button type="submit">KONTO ERSTELLEN →</button>
    </form>
</div>
"""

DASHBOARD_TEMPLATE = BASE_STYLE + """
<div class="card" style="width: 380px;">
    <div class="logo">7z</div>
    <h1>Willkommen, {{ username }}</h1>
    <div class="subtitle">Dein Konto ist bereit</div>

    <div class="tabs">
        <button class="tab-btn active" onclick="showTab('products', this)">Produkte</button>
        <button class="tab-btn" onclick="showTab('discord', this)">Discord</button>
    </div>

    <div id="tab-products" class="tab-content">
        {% for product in products %}
        <div class="product-row">
            <div>
                <div class="product-name">{{ product.name }}</div>
                <div class="product-desc">{{ product.description }}</div>
            </div>
            <a href="{{ url_for('download', product_id=product.id) }}">
                <button type="button" class="btn-small">↓ Download</button>
            </a>
        </div>
        {% endfor %}
        <div class="info" style="margin-top: 18px;">Melde dich im Loader mit deinem Benutzernamen und Passwort an.</div>
    </div>

    <div id="tab-discord" class="tab-content" style="display: none;">
        <div class="info" style="margin: 0 0 16px 0;">Tritt unserem Discord bei für Updates, News und Support.</div>
        <a href="{{ discord_url }}" target="_blank"><button type="button">DISCORD BEITRETEN →</button></a>
    </div>
</div>
"""


# ---------------------------------------------------------------------------
# Web-Routen
# ---------------------------------------------------------------------------

@app.route("/", methods=["GET"])
def index():
    return render_template_string(INDEX_TEMPLATE, error=None)


@app.route("/verify-key", methods=["POST"])
def verify_key():
    key = request.form.get("license_key", "").strip().upper()

    conn = get_db()
    row = conn.execute("SELECT * FROM license_keys WHERE key = ?", (key,)).fetchone()
    conn.close()

    if row is None:
        return render_template_string(INDEX_TEMPLATE, error="Dieser Lizenzschlüssel existiert nicht.")

    if row["used"]:
        return render_template_string(INDEX_TEMPLATE, error="Dieser Lizenzschlüssel wurde bereits verwendet.")

    expiry_date = datetime.strptime(row["expiry_date"], "%Y-%m-%d").date()
    if date.today() > expiry_date:
        return render_template_string(INDEX_TEMPLATE, error="Dieser Lizenzschlüssel ist abgelaufen.")

    session["pending_key"] = key
    return redirect(url_for("register"))


@app.route("/register", methods=["GET", "POST"])
def register():
    key = session.get("pending_key")
    if not key:
        return redirect(url_for("index"))

    conn = get_db()
    key_row = conn.execute("SELECT * FROM license_keys WHERE key = ? AND used = 0", (key,)).fetchone()
    if key_row is None:
        conn.close()
        session.pop("pending_key", None)
        return redirect(url_for("index"))

    if request.method == "GET":
        conn.close()
        return render_template_string(REGISTER_TEMPLATE, error=None, expiry=key_row["expiry_date"])

    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    confirm_password = request.form.get("confirm_password", "")

    if not username or not password:
        conn.close()
        return render_template_string(REGISTER_TEMPLATE, error="Bitte alle Felder ausfüllen.", expiry=key_row["expiry_date"])

    if password != confirm_password:
        conn.close()
        return render_template_string(REGISTER_TEMPLATE, error="Passwörter stimmen nicht überein.", expiry=key_row["expiry_date"])

    existing_user = conn.execute("SELECT username FROM users WHERE username = ?", (username,)).fetchone()
    if existing_user:
        conn.close()
        return render_template_string(REGISTER_TEMPLATE, error="Dieser Benutzername ist bereits vergeben.", expiry=key_row["expiry_date"])

    password_hash = hash_password(password)
    conn.execute(
        "INSERT INTO users (username, password_hash, expiry_date, license_key) VALUES (?, ?, ?, ?)",
        (username, password_hash, key_row["expiry_date"], key)
    )
    conn.execute("UPDATE license_keys SET used = 1 WHERE key = ?", (key,))
    conn.commit()
    conn.close()

    session.pop("pending_key", None)
    session["username"] = username
    return redirect(url_for("download_page"))


@app.route("/download-page", methods=["GET"])
def download_page():
    username = session.get("username")
    if not username:
        return redirect(url_for("index"))
    return render_template_string(
        DASHBOARD_TEMPLATE,
        username=username,
        products=PRODUCTS,
        discord_url=DISCORD_INVITE_URL
    )


@app.route("/download/<product_id>", methods=["GET"])
def download(product_id):
    if not session.get("username"):
        return redirect(url_for("index"))

    product = next((p for p in PRODUCTS if p["id"] == product_id), None)
    if product is None:
        return "Unbekanntes Produkt.", 404

    file_path = os.path.join(DOWNLOAD_FOLDER, product["filename"])
    if not os.path.isfile(file_path):
        return "Diese Datei wurde auf dem Server noch nicht hochgeladen.", 404

    return send_file(file_path, as_attachment=True)


# ---------------------------------------------------------------------------
# API für den Loader (Desktop-App)
# ---------------------------------------------------------------------------

@app.route("/api/login", methods=["POST"])
def api_login():
    data = request.get_json(silent=True) or {}
    username = data.get("username", "").strip()
    password = data.get("password", "")

    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()

    if user is None or not verify_password(password, user["password_hash"]):
        conn.close()
        return jsonify({"success": False, "message": "Benutzername oder Passwort ist falsch."}), 401

    expiry_date = datetime.strptime(user["expiry_date"], "%Y-%m-%d").date()
    if date.today() > expiry_date:
        conn.close()
        return jsonify({"success": False, "message": f"Konto ist am {expiry_date.strftime('%d.%m.%Y')} abgelaufen."}), 403

    token = secrets.token_hex(32)
    token_expiry = date.today() + timedelta(days=SESSION_TOKEN_LIFETIME_DAYS)
    conn.execute(
        "INSERT INTO sessions (token, username, expiry_date) VALUES (?, ?, ?)",
        (token, username, token_expiry.strftime("%Y-%m-%d"))
    )
    conn.commit()
    conn.close()

    return jsonify({
        "success": True,
        "username": username,
        "token": token,
        "account_expiry": user["expiry_date"]
    })


@app.route("/api/verify-token", methods=["POST"])
def api_verify_token():
    data = request.get_json(silent=True) or {}
    token = data.get("token", "")

    conn = get_db()
    session_row = conn.execute("SELECT * FROM sessions WHERE token = ?", (token,)).fetchone()

    if session_row is None:
        conn.close()
        return jsonify({"success": False, "message": "Sitzung ungültig, bitte erneut anmelden."}), 401

    token_expiry = datetime.strptime(session_row["expiry_date"], "%Y-%m-%d").date()
    if date.today() > token_expiry:
        conn.close()
        return jsonify({"success": False, "message": "Sitzung abgelaufen, bitte erneut anmelden."}), 401

    user = conn.execute("SELECT * FROM users WHERE username = ?", (session_row["username"],)).fetchone()
    conn.close()

    if user is None:
        return jsonify({"success": False, "message": "Konto nicht gefunden."}), 401

    account_expiry = datetime.strptime(user["expiry_date"], "%Y-%m-%d").date()
    if date.today() > account_expiry:
        return jsonify({"success": False, "message": f"Konto ist am {account_expiry.strftime('%d.%m.%Y')} abgelaufen."}), 403

    return jsonify({"success": True, "username": user["username"], "account_expiry": user["expiry_date"]})


# ---------------------------------------------------------------------------
# Einstiegspunkt
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    os.makedirs(DOWNLOAD_FOLDER, exist_ok=True)
    init_db()
    app.run(host="0.0.0.0", port=5000, debug=True)
