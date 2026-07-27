"""
Versão hospedável (na internet) do conversor de .xrk -> JSON.

Diferente de server.py (que roda só na sua máquina, em 127.0.0.1), este
aplicativo é feito pra ser publicado num provedor de hospedagem (Render,
Railway, PythonAnywhere, etc.), assim o dashboard consegue converter
arquivos de qualquer lugar — computador ou celular — sem precisar de nada
rodando localmente.

Rodar localmente para testar:
    pip install -r requirements-web.txt
    python -m xrk_toolkit.webapp
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

from flask import Flask, jsonify, request

from .dashboard_export import build_dashboard_data
from .loader import load_session

MAX_UPLOAD_MB = 60

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 1024 * 1024


@app.after_request
def add_cors_headers(resp):
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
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
