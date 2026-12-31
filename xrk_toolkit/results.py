"""
Endpoints da aba de lançamento de treino/corrida:
  1. usuário sobe foto/PDF/Word
  2. /api/resultados/analisar lê com IA (ou extrai tabela direto, p/ .docx) e
     devolve os dados pra o usuário conferir/corrigir na tela
  3. /api/resultados (POST) salva de fato, já confirmado
  4. /api/resultados/ranking-oficial — ranking de pilotos que lançaram
     treinos/corridas
  5. /api/karts/ranking — karts de aluguel mais rápidos/mais lentos
"""
from __future__ import annotations

import datetime as dt

from flask import Blueprint, jsonify, request
from flask_login import current_user, login_required

from .ai_parse import AIParseError, parse_docx_tables, parse_with_claude
from .models import RaceResult, RaceResultEntry, User, get_session

results_bp = Blueprint("results", __name__, url_prefix="/api")

_DOCX_EXTS = (".docx",)
_PDF_EXTS = (".pdf",)


def _origem_para(filename: str) -> str:
    low = (filename or "").lower()
    if low.endswith(_DOCX_EXTS):
        return "docx"
    if low.endswith(_PDF_EXTS):
        return "pdf"
    return "imagem"


@results_bp.route("/resultados/analisar", methods=["POST"])
@login_required
def analisar():
    """Recebe o arquivo (campo 'file'), extrai os dados e devolve pra
    conferência — NÃO salva nada ainda."""
    if "file" not in request.files:
        return jsonify(error='Nenhum arquivo enviado (campo "file" ausente).'), 400

    upload = request.files["file"]
    filename = upload.filename or "boletim"
    file_bytes = upload.read()
    origem = _origem_para(filename)

    dados = None
    if origem == "docx":
        dados = parse_docx_tables(file_bytes)

    if dados is None:
        try:
            dados = parse_with_claude(file_bytes, filename)
        except AIParseError as e:
            return jsonify(error=str(e)), 422

    return jsonify(origem=origem, arquivo=filename, dados=dados)


@results_bp.route("/resultados", methods=["POST"])
@login_required
def salvar_resultado():
    """Salva o boletim já conferido/corrigido pelo usuário na tela."""
    body = request.get_json(silent=True) or {}
    dados = body.get("dados") or {}
    pilotos = dados.get("pilotos") or []
    if not pilotos:
        return jsonify(error="Nenhum piloto para salvar."), 400

    db = get_session()
    try:
        data_hora = None
        if dados.get("data_hora"):
            try:
                data_hora = dt.datetime.fromisoformat(dados["data_hora"])
            except ValueError:
                data_hora = None

        resultado = RaceResult(
            enviado_por_id=current_user.id,
            kartodromo=dados.get("kartodromo"),
            categoria=dados.get("categoria"),
            data_hora=data_hora,
            tipo_evento=body.get("tipo_evento", "treino"),
            arquivo_original_nome=body.get("arquivo"),
            origem=body.get("origem"),
            status="confirmado",
        )
        db.add(resultado)
        db.flush()

        nomes_usuarios = {u.nome.strip().lower(): u.id for u in db.query(User).all()}

        for p in pilotos:
            nome = (p.get("nome_piloto") or "").strip()
            if not nome:
                continue
            entrada = RaceResultEntry(
                race_result_id=resultado.id,
                posicao=p.get("posicao"),
                numero_kart=p.get("numero_kart"),
                nome_piloto=nome,
                linked_user_id=nomes_usuarios.get(nome.lower()),
                melhor_volta_s=p.get("melhor_volta_s"),
                tempo_total_s=p.get("tempo_total_s"),
                gap_s=p.get("gap_s"),
                intervalo_s=p.get("intervalo_s"),
                ultima_volta_s=p.get("ultima_volta_s"),
                total_voltas=p.get("total_voltas"),
                velocidade_media=p.get("velocidade_media"),
                uf=p.get("uf"),
            )
            db.add(entrada)

        db.commit()
        return jsonify(ok=True, resultado_id=resultado.id, pilotos_salvos=len(pilotos))
    finally:
        db.close()


@results_bp.route("/resultados/ranking-oficial", methods=["GET"])
def ranking_oficial():
    """Ranking por melhor volta entre todos os boletins confirmados,
    opcionalmente filtrado por kartódromo (?kartodromo=) e categoria
    (?categoria=)."""
    kartodromo = request.args.get("kartodromo")
    categoria = request.args.get("categoria")

    db = get_session()
    try:
        q = db.query(RaceResultEntry, RaceResult).join(RaceResult).filter(
            RaceResult.status == "confirmado",
            RaceResultEntry.melhor_volta_s.isnot(None),
        )
        if kartodromo:
            q = q.filter(RaceResult.kartodromo == kartodromo)
        if categoria:
            q = q.filter(RaceResult.categoria == categoria)

        melhor_por_piloto: dict[str, tuple] = {}
        for entrada, resultado in q.all():
            chave = entrada.linked_user_id or f"nome:{entrada.nome_piloto.strip().lower()}"
            atual = melhor_por_piloto.get(chave)
            if atual is None or entrada.melhor_volta_s < atual[0].melhor_volta_s:
                melhor_por_piloto[chave] = (entrada, resultado)

        linhas = []
        for entrada, resultado in melhor_por_piloto.values():
            linhas.append(
                {
                    "nome_piloto": entrada.nome_piloto,
                    "usuario_id": entrada.linked_user_id,
                    "melhor_volta_s": entrada.melhor_volta_s,
                    "kartodromo": resultado.kartodromo,
                    "categoria": resultado.categoria,
                    "data_hora": resultado.data_hora.isoformat() if resultado.data_hora else None,
                }
            )
        linhas.sort(key=lambda r: r["melhor_volta_s"])
        for i, r in enumerate(linhas, start=1):
            r["posicao"] = i
        return jsonify(ranking=linhas)
    finally:
        db.close()


@results_bp.route("/karts/ranking", methods=["GET"])
def ranking_karts():
    """Karts de aluguel mais rápidos/mais lentos por kartódromo, com base na
    melhor volta de cada número de kart em qualquer boletim confirmado."""
    kartodromo = request.args.get("kartodromo")

    db = get_session()
    try:
        q = db.query(RaceResultEntry, RaceResult).join(RaceResult).filter(
            RaceResult.status == "confirmado",
            RaceResultEntry.melhor_volta_s.isnot(None),
            RaceResultEntry.numero_kart.isnot(None),
        )
        if kartodromo:
            q = q.filter(RaceResult.kartodromo == kartodromo)

        melhor_por_kart: dict[tuple, float] = {}
        contagem: dict[tuple, int] = {}
        for entrada, resultado in q.all():
            chave = (resultado.kartodromo or "?", entrada.numero_kart)
            melhor_por_kart[chave] = min(melhor_por_kart.get(chave, 1e9), entrada.melhor_volta_s)
            contagem[chave] = contagem.get(chave, 0) + 1

        linhas = [
            {
                "kartodromo": chave[0],
                "numero_kart": chave[1],
                "melhor_volta_s": tempo,
                "amostras": contagem[chave],
            }
            for chave, tempo in melhor_por_kart.items()
        ]
        linhas.sort(key=lambda r: r["melhor_volta_s"])
        return jsonify(karts=linhas)
    finally:
        db.close()
