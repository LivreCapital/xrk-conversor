"""
Endpoints de telemetria multiusuário:
  - salvar uma sessão convertida (vinculada ao usuário logado)
  - listar minhas sessões / pegar uma sessão (minha ou de outro usuário, pra
    comparar)
  - ranking de pilotos por melhor volta (aba "Ranking de pilotos da
    telemetria")
"""
from __future__ import annotations

import json

from flask import Blueprint, jsonify, request
from flask_login import current_user, login_required

from .models import TelemetrySession, get_session

telemetry_bp = Blueprint("telemetry_api", __name__, url_prefix="/api/telemetria")


def _sessao_resumo(s: TelemetrySession) -> dict:
    return {
        "id": s.id,
        "usuario_id": s.user_id,
        "apelido": s.apelido,
        "pista": s.pista,
        "categoria": s.categoria,
        "arquivo_original": s.arquivo_original,
        "data_sessao": s.data_sessao.isoformat() if s.data_sessao else None,
        "melhor_volta_s": s.melhor_volta_s,
        "numero_voltas": s.numero_voltas,
        "criado_em": s.criado_em.isoformat() if s.criado_em else None,
    }


@telemetry_bp.route("/sessoes", methods=["POST"])
@login_required
def salvar_sessao():
    """Recebe o JSON já convertido (o mesmo formato do dashboard) e guarda
    vinculado ao usuário logado, pra entrar nos rankings e comparativos."""
    data = request.get_json(silent=True) or {}
    payload = data.get("dados")
    if not payload:
        return jsonify(error='Campo "dados" (JSON da sessão) é obrigatório.'), 400

    meta = payload.get("meta", {}) if isinstance(payload, dict) else {}

    db = get_session()
    try:
        s = TelemetrySession(
            user_id=current_user.id,
            apelido=data.get("apelido") or meta.get("track"),
            pista=meta.get("track"),
            categoria=data.get("categoria"),
            arquivo_original=data.get("arquivo_original"),
            melhor_volta_s=meta.get("best_lap_time"),
            numero_voltas=meta.get("lap_count"),
            dados_json=json.dumps(payload),
        )
        db.add(s)
        db.commit()
        return jsonify(sessao=_sessao_resumo(s))
    finally:
        db.close()


@telemetry_bp.route("/sessoes", methods=["GET"])
@login_required
def minhas_sessoes():
    db = get_session()
    try:
        rows = (
            db.query(TelemetrySession)
            .filter_by(user_id=current_user.id)
            .order_by(TelemetrySession.criado_em.desc())
            .all()
        )
        return jsonify(sessoes=[_sessao_resumo(s) for s in rows])
    finally:
        db.close()


@telemetry_bp.route("/sessoes/<sessao_id>", methods=["GET"])
@login_required
def pegar_sessao(sessao_id):
    """Retorna os dados completos de uma sessão — do próprio usuário ou de
    outro, para alimentar o comparativo entre usuários."""
    db = get_session()
    try:
        s = db.get(TelemetrySession, sessao_id)
        if not s:
            return jsonify(error="Sessão não encontrada."), 404
        return jsonify(sessao=_sessao_resumo(s), dados=json.loads(s.dados_json))
    finally:
        db.close()


@telemetry_bp.route("/ranking", methods=["GET"])
def ranking():
    """Ranking de pilotos por melhor volta na telemetria, opcionalmente
    filtrado por pista (?pista=HLB)."""
    pista = request.args.get("pista")

    db = get_session()
    try:
        q = db.query(TelemetrySession).filter(TelemetrySession.melhor_volta_s.isnot(None))
        if pista:
            q = q.filter(TelemetrySession.pista == pista)

        melhor_por_usuario: dict[str, TelemetrySession] = {}
        for s in q.all():
            atual = melhor_por_usuario.get(s.user_id)
            if atual is None or (s.melhor_volta_s or 1e9) < (atual.melhor_volta_s or 1e9):
                melhor_por_usuario[s.user_id] = s

        linhas = []
        for s in melhor_por_usuario.values():
            linhas.append(
                {
                    "usuario_id": s.user_id,
                    "nome": s.usuario.nome if s.usuario else "?",
                    "pista": s.pista,
                    "melhor_volta_s": s.melhor_volta_s,
                    "sessao_id": s.id,
                }
            )
        linhas.sort(key=lambda r: r["melhor_volta_s"] or 1e9)
        for i, r in enumerate(linhas, start=1):
            r["posicao"] = i
        return jsonify(ranking=linhas)
    finally:
        db.close()
