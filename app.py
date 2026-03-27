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
            print(f"[github_push] {relative_path} -> {resp.status_code}: {resp.text[:200]}")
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
        return render_template("login.html", error="Usuario ou senha incorretos.")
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
        return jsonify({"error": "Apenas arquivos PDF sao aceitos"}), 400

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

    portfolio_data = {
        "date": body.get("date", ""),
        "positions": body.get("positions", []),
        "summary": body.get("summary", {}),
    }
    save_portfolio(portfolio_data)

    summary = body.get("summary", {})
    if summary.get("date") and summary.get("cota_liquida"):
        hist = load_quota_history()
        hist = [h for h in hist if h.get("date") != summary["date"]]
        hist.append({
            "date":         summary.get("date", ""),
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
    """Convert BTG US-format numbers: '1,419,808.95' or '(1,065.30)' to float.
    BTG PDFs use comma as thousands separator and period as decimal separator."""
    if s is None:
        return 0.0
    s = str(s).strip().replace("\xa0", "").replace(" ", "").replace("$", "")
    negative = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    s = s.replace(",", "")   # remove thousands commas
    try:
        return -float(s) if negative else float(s)
    except ValueError:
        return 0.0

def _parse_date_br(s):
    """'26/03/2026' -> '2026-03-26'"""
    try:
        return datetime.strptime(s.strip(), "%d/%m/%Y").strftime("%Y-%m-%d")
    except Exception:
        return s.strip() if s else ""

def _is_date(s):
    return bool(re.match(r"^\d{2}/\d{2}/\d{4}$", s.strip()))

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
    return "DEBENTURE"

def _extract_summary(text):
    """Extract summary fields from the Resumo da Carteira section."""
    summary = {}

    # Data da posicao — e.g. "Posicao:26/03/2026" or "Posicao: 26/03/2026"
    m = re.search(r"Posi[cç][aã]o[:\s]+(\d{2}/\d{2}/\d{4})", text, re.IGNORECASE)
    if m:
        summary["date"] = _parse_date_br(m.group(1))

    # Patrimonio — e.g. "PATRIMONIO 11,435,998.80"
    m = re.search(r"PATRIM[OÔ]NIO\s+([\d,]+\.[\d]+)", text, re.IGNORECASE)
    if m:
        summary["patrimonio"] = _clean_num(m.group(1))

    # Cota Liquida — long decimal like 1.065087410252
    m = re.search(r"COTA\s+L[IÍiíI]QUIDA\s+([\d.]+)", text, re.IGNORECASE)
    if not m:
        m = re.search(r"COTA LIQUIDA\s+([\d.]+)", text, re.IGNORECASE)
    if m:
        try:
            summary["cota_liquida"] = float(m.group(1))
        except ValueError:
            pass

    # Cota Bruta
    m = re.search(r"COTA\s+BRUTA\s+([\d.]+)", text, re.IGNORECASE)
    if m:
        try:
            summary["cota_bruta"] = float(m.group(1))
        except ValueError:
            pass

    # Quantidade de Cotas — e.g. "10,737,145.784303"
    m = re.search(r"QUANTIDADE\s+DE\s+COTAS\s+([\d,]+\.[\d]+)", text, re.IGNORECASE)
    if m:
        summary["num_cotas"] = _clean_num(m.group(1))

    # Duration — short decimal like "869.82"
    m = re.search(r"\bDURATION\s+(\d{1,6}\.\d{1,4})\b", text, re.IGNORECASE)
    if m:
        try:
            summary["duration"] = float(m.group(1))
        except ValueError:
            pass

    # Rentabilidades: look for the section header, then COTA line with 4 small decimals
    rent_m = re.search(
        r"Rentabilidades[\s\S]{0,300}?\bCOTA\b\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)",
        text, re.IGNORECASE
    )
    if rent_m:
        try:
            summary["rent_dia"]  = float(rent_m.group(1))
            summary["rent_mes"]  = float(rent_m.group(2))
            summary["rent_ano"]  = float(rent_m.group(3))
            summary["rent_acum"] = float(rent_m.group(4))
        except ValueError:
            pass

    # %CDI — e.g. "%CDI 87.3936 101.0860 101.2528 73.0189"
    cdi_m = re.search(
        r"%CDI\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)",
        text, re.IGNORECASE
    )
    if cdi_m:
        try:
            summary["cdi_dia"]  = float(cdi_m.group(1))
            summary["cdi_mes"]  = float(cdi_m.group(2))
            summary["cdi_ano"]  = float(cdi_m.group(3))
            summary["cdi_acum"] = float(cdi_m.group(4))
        except ValueError:
            pass

    return summary

# ── Text-based position parser ────────────────────────────────────

def _parse_titulo_line(tokens):
    """
    Parse a private/public title position line split into tokens.

    Private (CDB/LF/LFSC/LFSN/Debenture) columns:
      Data | Vencimento | Qtd | Titulo(1-2 words) |
      Financeiro | P.U. | Coupon/Rent | Ganho | QtdMargem | Emissor...

    Public (LFT) columns:
      Data | Vencimento | Qtd | Titulo(2 words) |
      Financeiro | P.U. | Coupon/Rent | Taxa | Ganho | QtdMargem | QtdTermo
    """
    if len(tokens) < 7:
        return None
    if not (_is_date(tokens[0]) and _is_date(tokens[1])):
        return None

    data_compra = _parse_date_br(tokens[0])
    vencimento  = _parse_date_br(tokens[1])
    quantidade  = _clean_num(tokens[2])

    # Title: 1 or 2 uppercase word tokens before first decimal number
    title_parts = []
    num_start = 3
    for i in range(3, min(8, len(tokens))):
        tok = tokens[i]
        if re.match(r"^[\d,]+\.[\d]+$", tok):
            num_start = i
            break
        title_parts.append(tok)

    if not title_parts:
        return None

    titulo = " ".join(title_parts)
    tipo   = _normalize_tipo(titulo)

    nums = tokens[num_start:]
    if len(nums) < 3:
        return None

    financeiro = _clean_num(nums[0])

    if tipo == "LFT":
        # nums: financeiro, pu, coupon/rent, taxa, ganho, qtd.margem, qtd.termo
        taxa    = nums[2] if len(nums) > 2 else ""
        ganho   = _clean_num(nums[4]) if len(nums) > 4 else 0
        emissor = "TESOURO NACIONAL"
    else:
        # nums: financeiro, pu, coupon/rent, ganho, qtd_margem, emissor...
        taxa  = nums[2] if len(nums) > 2 else ""
        ganho = _clean_num(nums[3]) if len(nums) > 3 else 0
        if len(nums) > 5:
            emissor = " ".join(nums[5:])
        elif len(nums) > 4 and not re.match(r"^[\d,.]+$", nums[4]):
            emissor = nums[4]
        else:
            emissor = ""

    return {
        "tipo":        tipo,
        "emissor":     emissor.strip(),
        "titulo":      titulo,
        "data_compra": data_compra,
        "vencimento":  vencimento,
        "quantidade":  quantidade,
        "financeiro":  financeiro,
        "taxa":        taxa,
        "ganho_diario": ganho,
    }

def _parse_fidc_line(tokens):
    """
    Parse a FIDC/portfolio line.
    Columns: CNPJ(14 digits) | Name... | Qtd | Quota | Financeiro | %PL | GanhoDiario
    """
    if len(tokens) < 8:
        return None
    cnpj = tokens[0]
    if not re.match(r"^\d{14}$", cnpj):
        return None

    try:
        ganho      = _clean_num(tokens[-1])
        pl_pct     = _clean_num(tokens[-2])
        financeiro = _clean_num(tokens[-3])
        name       = " ".join(tokens[1:-5])
        quantidade = _clean_num(tokens[-5])
    except (IndexError, ValueError):
        return None

    if financeiro == 0:
        return None

    return {
        "tipo":        "FIDC",
        "emissor":     name.strip(),
        "titulo":      name.strip(),
        "data_compra": "",
        "vencimento":  "",
        "quantidade":  quantidade,
        "financeiro":  financeiro,
        "taxa":        f"{pl_pct:.2f}% PL",
        "ganho_diario": ganho,
        "pl_pct":      pl_pct,
        "cnpj":        cnpj,
    }

def _parse_positions_from_text(full_text):
    """Parse positions line by line from pdfplumber extracted text."""
    positions = []
    seen = set()

    for raw_line in full_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        tokens = line.split()
        if len(tokens) < 5:
            continue

        pos = None
        if len(tokens) > 1 and _is_date(tokens[0]) and _is_date(tokens[1]):
            pos = _parse_titulo_line(tokens)
        elif re.match(r"^\d{14}$", tokens[0]):
            pos = _parse_fidc_line(tokens)

        if pos and pos.get("financeiro", 0) != 0:
            key = (pos.get("tipo"), pos.get("emissor"), pos.get("vencimento"), pos.get("financeiro"))
            if key not in seen:
                seen.add(key)
                positions.append(pos)

    return positions

TIPO_ORDER_LIST = ["LFT", "CDB", "LF", "LFSC", "LFSN", "DEBENTURE", "FIDC", "OUTROS"]

def parse_btg_pdf(pdf_bytes):
    """Main entry point: parse BTG PDF and return structured dict."""
    import pdfplumber

    full_text = ""
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for page in pdf.pages:
            full_text += (page.extract_text() or "") + "\n"

    summary   = _extract_summary(full_text)
    positions = _parse_positions_from_text(full_text)

    def sort_key(x):
        t = x.get("tipo", "OUTROS")
        idx = TIPO_ORDER_LIST.index(t) if t in TIPO_ORDER_LIST else 99
        return (idx, x.get("emissor", ""))

    positions.sort(key=sort_key)

    return {
        "date":      summary.get("date", ""),
        "summary":   summary,
        "positions": positions,
    }

# ─────────────────────────────────────────────────────────────────
# API — Debug PDF (returns raw extracted text)
# ─────────────────────────────────────────────────────────────────

@app.route("/api/debug-pdf", methods=["POST"])
@login_required
@admin_required
def api_debug_pdf():
    """Returns raw extracted text from PDF — use for debugging parsing."""
    if "file" not in request.files:
        return jsonify({"error": "Nenhum arquivo"}), 400
    import pdfplumber
    pdf_bytes = request.files["file"].read()
    full_text = ""
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for i, page in enumerate(pdf.pages):
            full_text += f"\n\n=== PAGE {i+1} ===\n"
            full_text += (page.extract_text() or "(sem texto)")
    return jsonify({"text": full_text})

# ─────────────────────────────────────────────────────────────────
# API — Auto-close (GitHub Actions webhook)
# ─────────────────────────────────────────────────────────────────

@app.route("/api/auto-close", methods=["POST"])
def api_auto_close():
    """Called daily by GitHub Actions to record the last known closing data."""
    secret = request.headers.get("X-Secret", "")
    if AUTO_CLOSE_SECRET and secret != AUTO_CLOSE_SECRET:
        return jsonify({"error": "Unauthorized"}), 401

    portfolio = load_portfolio()
    summary   = portfolio.get("summary", {})

    if not summary.get("date"):
        return jsonify({"error": "Sem dados de carteira para fechar"}), 400

    hist = load_quota_history()
    if summary["date"] in [h.get("date") for h in hist]:
        return jsonify({"ok": True, "msg": "Ja registrado", "date": summary["date"]})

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
