import base64
import io
import json
import os
import re
import threading
from datetime import datetime, date
from functools import wraps

from flask import Flask, jsonify, render_template, request, session, redirect, url_for

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-change-me")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR  = os.path.join(BASE_DIR, "data")

LOGIN_USER  = os.environ.get("LOGIN_USER",  "admin")
LOGIN_PASS  = os.environ.get("LOGIN_PASSWORD", "")
VIEWER_USER = os.environ.get("VIEWER_USER",  "")
VIEWER_PASS = os.environ.get("VIEWER_PASSWORD", "")

GITHUB_TOKEN  = os.environ.get("GITHUB_TOKEN",  "")
GITHUB_REPO   = os.environ.get("GITHUB_REPO",   "")
GITHUB_BRANCH = os.environ.get("GITHUB_BRANCH", "main")

AUTO_CLOSE_SECRET = os.environ.get("AUTO_CLOSE_SECRET", "")

# ── file paths ────────────────────────────────────────────────────
PORTFOLIO_FILE     = os.path.join(DATA_DIR, "portfolio.json")
QUOTA_HISTORY_FILE = os.path.join(DATA_DIR, "quota_history.json")
FUND_CONFIG_FILE   = os.path.join(DATA_DIR, "fund_config.json")

# ─────────────────────────────────────────────────────────────────
# GitHub push helper (fire-and-forget)
# ─────────────────────────────────────────────────────────────────

def _github_push(relative_path, content_str, commit_msg):
    if not GITHUB_TOKEN or not GITHUB_REPO:
        return
    try:
        import requests as req
        headers = {
            "Authorization": f"token {GITHUB_TOKEN}",
            "Accept": "application/vnd.github.v3+json",
        }
        api_url = f"https://api.github.com/repos/{GITHUB_REPO}/contents/{relative_path}"
        r   = req.get(api_url, headers=headers, timeout=10)
        sha = r.json().get("sha") if r.ok else None
        payload = {
            "message": commit_msg,
            "content": base64.b64encode(content_str.encode("utf-8")).decode(),
            "branch":  GITHUB_BRANCH,
        }
        if sha:
            payload["sha"] = sha
        resp = req.put(api_url, json=payload, headers=headers, timeout=15)
        if not resp.ok:
            print(f"[github_push] {relative_path} → {resp.status_code}: {resp.text[:200]}")
    except Exception as e:
        print(f"[github_push] error: {e}")

def github_push_async(relative_path, content_str, commit_msg):
    t = threading.Thread(
        target=_github_push, args=(relative_path, content_str, commit_msg), daemon=True
    )
    t.start()

# ─────────────────────────────────────────────────────────────────
# File helpers
# ─────────────────────────────────────────────────────────────────

def _ensure_data_dir():
    os.makedirs(DATA_DIR, exist_ok=True)

def load_json(path, default):
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def save_json(path, data, push_path=None, commit_msg=None):
    _ensure_data_dir()
    content = json.dumps(data, ensure_ascii=False, indent=2)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    if push_path and commit_msg:
        github_push_async(push_path, content, commit_msg)

def load_portfolio():
    return load_json(PORTFOLIO_FILE, {"date": "", "positions": [], "summary": {}})

def save_portfolio(data):
    save_json(PORTFOLIO_FILE, data, "data/portfolio.json", "chore: update portfolio via upload")

def load_quota_history():
    return load_json(QUOTA_HISTORY_FILE, [])

def save_quota_history(data):
    save_json(QUOTA_HISTORY_FILE, data, "data/quota_history.json", "chore: update quota history")

def load_fund_config():
    defaults = {
        "nome": "HARBOUR JACUY FIRF",
        "cnpj": "",
        "benchmark": "CDI",
    }
    stored = load_json(FUND_CONFIG_FILE, {})
    return {**defaults, **stored}

# ─────────────────────────────────────────────────────────────────
# Auth decorators
# ─────────────────────────────────────────────────────────────────

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user" not in session:
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated

def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if session.get("role") != "admin":
            return jsonify({"error": "Acesso negado"}), 403
        return f(*args, **kwargs)
    return decorated

# ─────────────────────────────────────────────────────────────────
# Routes — Auth
# ─────────────────────────────────────────────────────────────────

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        u = request.form.get("username", "").strip()
        p = request.form.get("password", "").strip()
        if u == LOGIN_USER and p == LOGIN_PASS:
            session["user"] = u
            session["role"] = "admin"
            return redirect(url_for("index"))
        if VIEWER_USER and u == VIEWER_USER and p == VIEWER_PASS:
            session["user"] = u
            session["role"] = "viewer"
            return redirect(url_for("index"))
        return render_template("login.html", error="Usuário ou senha incorretos.")
    return render_template("login.html", error=None)

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

# ─────────────────────────────────────────────────────────────────
# Routes — Main
# ─────────────────────────────────────────────────────────────────

@app.route("/")
@login_required
def index():
    return render_template("index.html", role=session.get("role", "viewer"))

# ─────────────────────────────────────────────────────────────────
# API — Portfolio
# ─────────────────────────────────────────────────────────────────

@app.route("/api/portfolio")
@login_required
def api_portfolio():
    data = load_portfolio()
    return jsonify(data)

@app.route("/api/quota-history")
@login_required
def api_quota_history():
    hist = load_quota_history()
    return jsonify(sorted(hist, key=lambda x: x.get("date", ""), reverse=True))

@app.route("/api/quota-history/<date_str>", methods=["DELETE"])
@login_required
@admin_required
def api_delete_quota(date_str):
    hist = load_quota_history()
    hist = [h for h in hist if h.get("date") != date_str]
    save_quota_history(hist)
    return jsonify({"ok": True})

@app.route("/api/fund-config")
@login_required
def api_fund_config():
    return jsonify(load_fund_config())

# ─────────────────────────────────────────────────────────────────
# API — PDF Upload & Parsing
# ─────────────────────────────────────────────────────────────────

@app.route("/api/upload-pdf", methods=["POST"])
@login_required
@admin_required
def api_upload_pdf():
    if "file" not in request.files:
        return jsonify({"error": "Nenhum arquivo enviado"}), 400
    f = request.files["file"]
    if not f.filename.lower().endswith(".pdf"):
        return jsonify({"error": "Apenas arquivos PDF são aceitos"}), 400

    pdf_bytes = f.read()
    try:
        result = parse_btg_pdf(pdf_bytes)
        return jsonify({"ok": True, "data": result})
    except Exception as e:
        return jsonify({"error": f"Erro ao processar PDF: {str(e)}"}), 500

@app.route("/api/save-position", methods=["POST"])
@login_required
@admin_required
def api_save_position():
    body = request.get_json(force=True)
    if not body:
        return jsonify({"error": "Payload vazio"}), 400

    # Salva carteira
    portfolio_data = {
        "date": body.get("date", ""),
        "positions": body.get("positions", []),
        "summary": body.get("summary", {}),
    }
    save_portfolio(portfolio_data)

    # Adiciona ao histórico de cotas
    summary = body.get("summary", {})
    if summary.get("date") and summary.get("cota_liquida"):
        hist = load_quota_history()
        # Remove entrada existente da mesma data
        hist = [h for h in hist if h.get("date") != summary["date"]]
        hist.append({
            "date":        summary.get("date", ""),
            "cota_liquida": summary.get("cota_liquida", 0),
            "cota_bruta":   summary.get("cota_bruta", 0),
            "patrimonio":   summary.get("patrimonio", 0),
            "num_cotas":    summary.get("num_cotas", 0),
            "duration":     summary.get("duration", 0),
            "rent_dia":     summary.get("rent_dia", 0),
            "rent_mes":     summary.get("rent_mes", 0),
            "rent_ano":     summary.get("rent_ano", 0),
            "rent_acum":    summary.get("rent_acum", 0),
            "cdi_dia":      summary.get("cdi_dia", 0),
            "cdi_mes":      summary.get("cdi_mes", 0),
            "cdi_ano":      summary.get("cdi_ano", 0),
            "cdi_acum":     summary.get("cdi_acum", 0),
        })
        save_quota_history(hist)

    return jsonify({"ok": True})

# ─────────────────────────────────────────────────────────────────
# PDF Parser — BTG Pactual layout
# ─────────────────────────────────────────────────────────────────

def _clean_num(s):
    """Convert '1.419.808,95' or '(1.065,30)' to float."""
    if s is None:
        return 0.0
    s = str(s).strip().replace("\xa0", "")
    negative = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    s = s.replace(".", "").replace(",", ".")
    try:
        val = float(s)
        return -val if negative else val
    except ValueError:
        return 0.0

def _parse_date_br(s):
    """'26/03/2026' → '2026-03-26'"""
    try:
        return datetime.strptime(s.strip(), "%d/%m/%Y").strftime("%Y-%m-%d")
    except Exception:
        return s.strip() if s else ""

def _extract_summary(text):
    """Extract summary fields from the Resumo da Carteira section."""
    summary = {}

    # Data da posição (from header e.g. "Posição:26/03/2026")
    m = re.search(r"Posi[çc][aã]o[:\s]+(\d{2}/\d{2}/\d{4})", text, re.IGNORECASE)
    if m:
        summary["date"] = _parse_date_br(m.group(1))

    # Patrimônio
    m = re.search(r"PATRIM[ÔO]NIO\s+([\d.,]+)", text)
    if m:
        summary["patrimonio"] = _clean_num(m.group(1))

    # Cota Líquida
    m = re.search(r"COTA\s+L[ÍI]QUIDA\s+([\d.]+)", text)
    if m:
        summary["cota_liquida"] = float(m.group(1))

    # Cota Bruta
    m = re.search(r"COTA\s+BRUTA\s+([\d.]+)", text)
    if m:
        summary["cota_bruta"] = float(m.group(1))

    # Quantidade de Cotas
    m = re.search(r"QUANTIDADE\s+DE\s+COTAS\s+([\d.,]+)", text)
    if m:
        summary["num_cotas"] = _clean_num(m.group(1))

    # Duration
    m = re.search(r"DURATION\s+([\d.,]+)", text)
    if m:
        summary["duration"] = _clean_num(m.group(1))

    # Rentabilidades — linha: COTA  0.0474  1.0597  3.2845  6.5087
    m = re.search(
        r"COTA\s+([\d.,]+)\s+([\d.,]+)\s+([\d.,]+)\s+([\d.,]+)", text
    )
    if m:
        summary["rent_dia"]  = _clean_num(m.group(1))
        summary["rent_mes"]  = _clean_num(m.group(2))
        summary["rent_ano"]  = _clean_num(m.group(3))
        summary["rent_acum"] = _clean_num(m.group(4))

    # %CDI linha: %CDI  87.3936  101.0860  101.2528  73.0189
    m = re.search(
        r"%CDI\s+([\d.,]+)\s+([\d.,]+)\s+([\d.,]+)\s+([\d.,]+)", text
    )
    if m:
        summary["cdi_dia"]  = _clean_num(m.group(1))
        summary["cdi_mes"]  = _clean_num(m.group(2))
        summary["cdi_ano"]  = _clean_num(m.group(3))
        summary["cdi_acum"] = _clean_num(m.group(4))

    return summary

# Mapeamento: palavras-chave → tipo normalizado
_TIPO_MAP = {
    "LFT":       "LFT",
    "CDB":       "CDB",
    "LF CDIE":   "LF",
    "LF":        "LF",
    "LFSC":      "LFSC",
    "LFSN":      "LFSN",
    "DEBENTURE": "DEBENTURE",
    "FIDC":      "FIDC",
    "FI RF":     "FI RF",
    "FI ":       "FI RF",
}

def _normalize_tipo(titulo):
    t = titulo.upper()
    if "LFSC" in t:
        return "LFSC"
    if "LFSN" in t:
        return "LFSN"
    if "LFT" in t:
        return "LFT"
    if "LF" in t:
        return "LF"
    if "CDB" in t:
        return "CDB"
    if "FIDC" in t:
        return "FIDC"
    if "DEBENTURE" in t or any(c.isalpha() and len(titulo) == 6 for c in [titulo]):
        return "DEBENTURE"
    return "OUTROS"

def _parse_positions_pdfplumber(pdf_bytes):
    """
    Parse positions from BTG PDF using pdfplumber.
    Returns list of position dicts.
    """
    import pdfplumber

    positions = []
    full_text = ""

    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for page in pdf.pages:
            # Extract tables
            tables = page.extract_tables()
            for table in tables:
                for row in table:
                    if row is None or len(row) < 5:
                        continue
                    # Clean row cells
                    row = [str(c).strip() if c else "" for c in row]

                    # Skip header rows
                    first = row[0].upper()
                    if any(h in first for h in ["DATA", "CNPJ", "ATIVOS", "NOME", "PORTFOLIO", "RESUMO"]):
                        continue

                    # Detect row type based on content patterns
                    # Pattern: date / date / qty / tipo / financeiro / pu / taxa / ganho / qtdmarg / emissor
                    # OR:      cnpj / portfolio / qty / quota / financeiro / %pl / ganho
                    pos = _try_parse_titulo_row(row)
                    if pos:
                        positions.append(pos)
                        continue
                    pos = _try_parse_fidc_row(row)
                    if pos:
                        positions.append(pos)

            # Also extract raw text for summary
            page_text = page.extract_text() or ""
            full_text += page_text + "\n"

    return positions, full_text

def _is_date(s):
    return bool(re.match(r"\d{2}/\d{2}/\d{4}", s.strip()))

def _try_parse_titulo_row(row):
    """
    Expected columns (private titles):
    Data | Vencimento | Quantidade | Titulo | Financeiro | P.U. | Coupon/Rent | Ganho Diários | QtdMargem | Emissor
    OR for public LFT:
    Data | Vencimento | Quantidade | Título | Financeiro | P.U. | Coupon/Rent | Taxa | Ganho | QtdMargem | QtdTermo
    """
    if len(row) < 6:
        return None
    if not (_is_date(row[0]) and _is_date(row[1])):
        return None

    titulo  = row[3].strip() if len(row) > 3 else ""
    if not titulo:
        return None

    tipo    = _normalize_tipo(titulo)
    financ  = _clean_num(row[4]) if len(row) > 4 else 0
    ganho   = _clean_num(row[7]) if len(row) > 7 else 0
    emissor = row[9].strip()    if len(row) > 9 else ""

    # For LFT (public), emissor is not in same position
    if tipo == "LFT":
        emissor = "TESOURO NACIONAL"
        taxa_str = row[7].strip() if len(row) > 7 else ""
        ganho    = _clean_num(row[8]) if len(row) > 8 else 0
    else:
        taxa_str = row[6].strip() if len(row) > 6 else ""

    return {
        "tipo":        tipo,
        "emissor":     emissor,
        "titulo":      titulo,
        "data_compra": _parse_date_br(row[0]),
        "vencimento":  _parse_date_br(row[1]),
        "quantidade":  _clean_num(row[2]) if len(row) > 2 else 0,
        "financeiro":  financ,
        "taxa":        taxa_str,
        "ganho_diario": ganho,
    }

def _try_parse_fidc_row(row):
    """
    Expected columns (FIDCs / portfolio):
    CNPJ | Portfolio | Quantidade | Quota | Financeiro | % P.L. | Ganho Diário
    """
    if len(row) < 6:
        return None
    cnpj = row[0].strip()
    # CNPJ pattern: 14 digits with dots/slashes
    if not re.match(r"\d{2}[\.\d]{10,}", cnpj.replace(".", "").replace("/", "").replace("-", "")):
        return None

    return {
        "tipo":       "FIDC",
        "emissor":    row[1].strip() if len(row) > 1 else "",
        "titulo":     row[1].strip() if len(row) > 1 else "",
        "data_compra": "",
        "vencimento": "",
        "quantidade": _clean_num(row[2]) if len(row) > 2 else 0,
        "financeiro": _clean_num(row[4]) if len(row) > 4 else 0,
        "taxa":       f"{_clean_num(row[5]):.2f}% P.L." if len(row) > 5 else "",
        "ganho_diario": _clean_num(row[6]) if len(row) > 6 else 0,
        "cnpj":       cnpj,
    }

def parse_btg_pdf(pdf_bytes):
    """
    Main entry point: parse BTG PDF and return structured dict.
    """
    positions, full_text = _parse_positions_pdfplumber(pdf_bytes)
    summary = _extract_summary(full_text)

    # Deduplicate and sort
    seen = set()
    unique_positions = []
    for p in positions:
        key = (p.get("tipo"), p.get("emissor"), p.get("vencimento"), p.get("financeiro"))
        if key not in seen and p.get("financeiro", 0) != 0:
            seen.add(key)
            unique_positions.append(p)

    unique_positions.sort(key=lambda x: (x.get("tipo", ""), x.get("emissor", "")))

    return {
        "date":      summary.get("date", ""),
        "summary":   summary,
        "positions": unique_positions,
    }

# ─────────────────────────────────────────────────────────────────
# API — Auto-close (GitHub Actions webhook)
# ─────────────────────────────────────────────────────────────────

@app.route("/api/auto-close", methods=["POST"])
def api_auto_close():
    """Called daily by GitHub Actions to record the last known closing data."""
    secret = request.headers.get("X-Secret", "")
    if AUTO_CLOSE_SECRET and secret != AUTO_CLOSE_SECRET:
        return jsonify({"error": "Unauthorized"}), 401

    # Reads last portfolio date as the closing date
    portfolio = load_portfolio()
    summary   = portfolio.get("summary", {})
    today     = date.today().isoformat()

    if not summary.get("date"):
        return jsonify({"error": "Sem dados de carteira para fechar"}), 400

    hist = load_quota_history()
    existing_dates = [h.get("date") for h in hist]
    if summary["date"] in existing_dates:
        return jsonify({"ok": True, "msg": "Já registrado", "date": summary["date"]})

    hist.append({
        "date":         summary["date"],
        "cota_liquida": summary.get("cota_liquida", 0),
        "cota_bruta":   summary.get("cota_bruta", 0),
        "patrimonio":   summary.get("patrimonio", 0),
        "num_cotas":    summary.get("num_cotas", 0),
        "duration":     summary.get("duration", 0),
        "rent_dia":     summary.get("rent_dia", 0),
        "rent_mes":     summary.get("rent_mes", 0),
        "rent_ano":     summary.get("rent_ano", 0),
        "rent_acum":    summary.get("rent_acum", 0),
        "cdi_dia":      summary.get("cdi_dia", 0),
        "cdi_mes":      summary.get("cdi_mes", 0),
        "cdi_ano":      summary.get("cdi_ano", 0),
        "cdi_acum":     summary.get("cdi_acum", 0),
    })
    save_quota_history(hist)
    return jsonify({"ok": True, "date": summary["date"]})

# ─────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    _ensure_data_dir()
    app.run(debug=True, port=5001)
