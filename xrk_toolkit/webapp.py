"""
Backend da plataforma (web + app). Junta:
  - /convert            conversor .xrk -> JSON (já existia)
  - /api/auth/*         cadastro / login / sessão
  - /api/telemetria/*   sessões de telemetria por usuário + ranking
  - /api/resultados/*   lançamento de treino/corrida (com leitura por IA)
  - /api/karts/ranking  karts de aluguel mais rápidos/mais lentos

Rodar localmente para testar:
    pip install -r requirements-web.txt
    python -m xrk_toolkit.webapp
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

from flask import Flask, jsonify, request

from .auth import auth_bp, init_login
from .copa import copa_bp
from .dashboard_export import build_dashboard_data
from .loader import load_session
from .models import init_db
from .results import results_bp
from .telemetry_api import telemetry_bp

MAX_UPLOAD_MB = 60

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 1024 * 1024
_SECRET = os.environ.get("SECRET_KEY", "").strip()
if not _SECRET:
    if "PORT" in os.environ:  # rodando na hospedagem (Render): exige chave de verdade
        raise RuntimeError(
            "Falta a variável de ambiente SECRET_KEY no servidor. "
            "Sem ela o login não é seguro, então o servidor não inicia."
        )
    _SECRET = "chave-so-para-testes-locais"  # uso local apenas
app.config["SECRET_KEY"] = _SECRET
app.config["SESSION_COOKIE_SAMESITE"] = "None"
app.config["SESSION_COOKIE_SECURE"] = True

init_db()
init_login(app)
app.register_blueprint(auth_bp)
app.register_blueprint(telemetry_bp)
app.register_blueprint(results_bp)
app.register_blueprint(copa_bp)


# Sites que podem usar o login (cookies). Outros endereços só alcançam rotas
# públicas como /convert, sem cookies. Adicione mais em CORS_ORIGINS (separados por vírgula).
_ORIGENS_LOGIN = {
    "https://fox-racing.netlify.app",
    "http://localhost:8910",
    "http://127.0.0.1:8910",
} | {o.strip() for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip()}


@app.after_request
def add_cors_headers(resp):
    origin = request.headers.get("Origin")
    if origin and origin in _ORIGENS_LOGIN:
        resp.headers["Access-Control-Allow-Origin"] = origin
        resp.headers["Access-Control-Allow-Credentials"] = "true"
        resp.headers["Vary"] = "Origin"
    else:
        resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, DELETE, OPTIONS"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
    return resp


@app.route("/ping", methods=["GET"])
def ping():
    return jsonify(ok=True)


@app.route("/convert", methods=["POST", "OPTIONS"])
def convert():
    if request.method == "OPTIONS":
        return ("", 204)

    if "file" not in request.files:
        return jsonify(error='Nenhum arquivo enviado (campo "file" ausente).'), 400

    upload = request.files["file"]
    filename = upload.filename or "sessao.xrk"

    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".xrk", delete=False) as tmp:
            upload.save(tmp.name)
            tmp_path = tmp.name

        session = load_session(tmp_path)
        session.path = Path(filename)  # devolve o nome original no resultado
        payload = build_dashboard_data(session)
        return jsonify(payload)

    except Exception as e:
        return jsonify(error=str(e)), 500

    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)


def main():
    port = int(os.environ.get("PORT", 8722))
    # Render/Railway/etc set PORT automatically when hosting — bind to all
    # interfaces in that case. Running locally (no PORT set), bind only to
    # 127.0.0.1, which is the safer default for a service on your own machine.
    host = "0.0.0.0" if "PORT" in os.environ else "127.0.0.1"
    app.run(host=host, port=port)


if __name__ == "__main__":
    main()
