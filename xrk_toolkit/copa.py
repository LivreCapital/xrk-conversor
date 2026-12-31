"""
Aba "Copa Fox Racing" — resultado de cada etapa e classificação do
campeonato, de acordo com o Regulamento Oficial (temporada 2027):

  * Pontuação de corrida no sistema F1 (25-18-15-12-10-8-6-4-2-1).
  * +1 ponto bônus para a pole position, +1 para a volta mais rápida.
  * Nos grids B/C, a pontuação da etapa é multiplicada pelo "fator de
    pontuação" (nº de participantes efetivos naquele grid / 20).
  * Penalidade de pontos (ex.: art. 4.9 — saiu da lista em cima da hora)
    é descontada já pronta, sem ser afetada pelo fator de grid.
  * 8 etapas, 2 descartes — fica valendo a soma dos 6 melhores resultados.
  * Critério de desempate: mais vitórias, depois mais 2º lugares, depois
    mais 3º lugares, e assim por diante.

Reaproveita as tabelas RaceResult/RaceResultEntry já existentes (campos
campeonato/etapa_numero/grid), só que com um campeonato fixo
("copa_fox_racing_2027") pra não se misturar com treinos avulsos/karts de
aluguel.
"""
from __future__ import annotations

import datetime as dt

from flask import Blueprint, jsonify, request
from flask_login import current_user

from .ai_parse import (
    AIParseError,
    parse_docx_tables,
    parse_nomes_com_ia,
    parse_with_claude,
    parse_xlsx_nomes,
)
from .auth import admin_required
from .models import CopaInscrito, RaceResult, RaceResultEntry, User, get_session

copa_bp = Blueprint("copa", __name__, url_prefix="/api/copa")

CAMPEONATO_ID = "copa_fox_racing_2027"

PONTOS_POSICAO = {1: 25, 2: 18, 3: 15, 4: 12, 5: 10, 6: 8, 7: 6, 8: 4, 9: 2, 10: 1}
NUM_DESCARTES = 2


def _fator_grid(grid: str, qtd_participantes: int) -> float:
    if grid == "A" or not grid:
        return 1.0
    return min(qtd_participantes / 20.0, 1.0)


def _nomes_inscritos(db) -> set[str]:
    """Nomes (em minúsculo) dos inscritos ativos da Copa — quem não está
    nessa lista participou da bateria mas não conta ponto no campeonato."""
    rows = (
        db.query(CopaInscrito)
        .filter(CopaInscrito.campeonato == CAMPEONATO_ID, CopaInscrito.ativo.is_(True))
        .all()
    )
    return {r.nome.strip().lower() for r in rows}


# ---------------------------------------------------------------------------
# Inscritos
# ---------------------------------------------------------------------------


@copa_bp.route("/inscritos", methods=["GET"])
def listar_inscritos():
    db = get_session()
    try:
        rows = (
            db.query(CopaInscrito)
            .filter(CopaInscrito.campeonato == CAMPEONATO_ID, CopaInscrito.ativo.is_(True))
            .order_by(CopaInscrito.nome)
            .all()
        )
        return jsonify(inscritos=[{"id": r.id, "nome": r.nome} for r in rows])
    finally:
        db.close()


@copa_bp.route("/inscritos", methods=["POST"])
@admin_required
def adicionar_inscrito():
    body = request.get_json(silent=True) or {}
    nome = (body.get("nome") or "").strip()
    if not nome:
        return jsonify(error="Informe o nome do piloto."), 400
    db = get_session()
    try:
        ja_existe = (
            db.query(CopaInscrito)
            .filter(
                CopaInscrito.campeonato == CAMPEONATO_ID,
                CopaInscrito.ativo.is_(True),
            )
            .filter(CopaInscrito.nome.ilike(nome))
            .first()
        )
        if ja_existe:
            return jsonify(error="Esse piloto já está inscrito.", id=ja_existe.id), 409

        nomes_usuarios = {u.nome.strip().lower(): u.id for u in db.query(User).all()}
        inscrito = CopaInscrito(
            campeonato=CAMPEONATO_ID,
            nome=nome,
            user_id=nomes_usuarios.get(nome.lower()),
        )
        db.add(inscrito)
        db.commit()
        return jsonify(ok=True, id=inscrito.id)
    finally:
        db.close()


@copa_bp.route("/inscritos/importar", methods=["POST"])
@admin_required
def importar_inscritos():
    """Importa em massa a lista de inscritos a partir de uma planilha Excel
    (.xlsx) — tenta ler direto a coluna de nomes e, se não conseguir
    (layout fora do padrão), cai pra leitura por IA."""
    if "file" not in request.files:
        return jsonify(error='Nenhum arquivo enviado (campo "file" ausente).'), 400

    upload = request.files["file"]
    filename = upload.filename or "inscritos.xlsx"
    file_bytes = upload.read()

    nomes = parse_xlsx_nomes(file_bytes)
    lido_por_ia = False
    if nomes is None:
        try:
            nomes = parse_nomes_com_ia(file_bytes, filename)
            lido_por_ia = True
        except AIParseError as e:
            return jsonify(error=str(e)), 422

    if not nomes:
        return jsonify(error="Não encontrei nenhum nome nessa planilha."), 422

    db = get_session()
    try:
        existentes = _nomes_inscritos(db)
        nomes_usuarios = {u.nome.strip().lower(): u.id for u in db.query(User).all()}

        adicionados, duplicados = [], []
        vistos_nesta_importacao = set()
        for nome in nomes:
            nome = nome.strip()
            chave = nome.lower()
            if not nome or chave in existentes or chave in vistos_nesta_importacao:
                if nome:
                    duplicados.append(nome)
                continue
            vistos_nesta_importacao.add(chave)
            db.add(CopaInscrito(campeonato=CAMPEONATO_ID, nome=nome, user_id=nomes_usuarios.get(chave)))
            adicionados.append(nome)

        db.commit()
        return jsonify(
            ok=True,
            lido_por_ia=lido_por_ia,
            adicionados=adicionados,
            duplicados=duplicados,
            total_lido=len(nomes),
        )
    finally:
        db.close()


@copa_bp.route("/inscritos/<inscrito_id>", methods=["DELETE"])
@admin_required
def remover_inscrito(inscrito_id):
    db = get_session()
    try:
        row = db.query(CopaInscrito).filter(CopaInscrito.id == inscrito_id).first()
        if not row:
            return jsonify(error="Inscrito não encontrado."), 404
        row.ativo = False
        db.commit()
        return jsonify(ok=True)
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Lançamento de etapa — upload com leitura automática (foto/PDF/Word)
# ---------------------------------------------------------------------------


def _origem_para(filename: str) -> str:
    low = (filename or "").lower()
    if low.endswith(".docx"):
        return "docx"
    if low.endswith(".pdf"):
        return "pdf"
    return "imagem"


@copa_bp.route("/etapas/analisar", methods=["POST"])
@admin_required
def analisar_etapa():
    """Lê o boletim de uma bateria (foto/PDF/Word) com IA (ou extração direta
    de tabela, no caso de .docx) e já marca, pra cada piloto encontrado, se
    ele está ou não na lista de inscritos da Copa — não salva nada ainda."""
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

    db = get_session()
    try:
        inscritos = _nomes_inscritos(db)
        for p in dados.get("pilotos") or []:
            nome = (p.get("nome_piloto") or "").strip()
            p["inscrito"] = nome.lower() in inscritos
    finally:
        db.close()

    return jsonify(origem=origem, arquivo=filename, dados=dados)


@copa_bp.route("/etapas", methods=["POST"])
@admin_required
def salvar_etapa():
    """Lança (ou relança) o resultado oficial de uma etapa/grid da Copa."""
    body = request.get_json(silent=True) or {}
    etapa_numero = body.get("etapa_numero")
    grid = (body.get("grid") or "A").upper()
    pilotos = body.get("pilotos") or []

    if not etapa_numero:
        return jsonify(error="Informe o número da etapa."), 400
    if grid not in ("A", "B", "C"):
        return jsonify(error="Grid inválido (use A, B ou C)."), 400
    if not pilotos:
        return jsonify(error="Nenhum piloto para salvar."), 400

    db = get_session()
    try:
        data_hora = None
        if body.get("data_hora"):
            try:
                data_hora = dt.datetime.fromisoformat(body["data_hora"])
            except ValueError:
                data_hora = None

        # relançar a mesma etapa/grid substitui o resultado anterior
        antigos = db.query(RaceResult).filter(
            RaceResult.campeonato == CAMPEONATO_ID,
            RaceResult.etapa_numero == int(etapa_numero),
            RaceResult.grid == grid,
        ).all()
        for ant in antigos:
            db.query(RaceResultEntry).filter(RaceResultEntry.race_result_id == ant.id).delete()
            db.delete(ant)
        db.flush()

        resultado = RaceResult(
            enviado_por_id=current_user.id,
            kartodromo=body.get("kartodromo"),
            categoria="Copa Fox Racing",
            data_hora=data_hora,
            tipo_evento="corrida_oficial",
            status="confirmado",
            campeonato=CAMPEONATO_ID,
            etapa_numero=int(etapa_numero),
            grid=grid,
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
                pole_position=bool(p.get("pole_position")),
                volta_mais_rapida=bool(p.get("volta_mais_rapida")),
                penalidade_pontos=int(p.get("penalidade_pontos") or 0),
            )
            db.add(entrada)

        db.commit()
        return jsonify(ok=True, resultado_id=resultado.id, pilotos_salvos=len(pilotos))
    finally:
        db.close()


@copa_bp.route("/etapas", methods=["GET"])
def listar_etapas():
    """Resumo de todas as etapas/grids já lançados (pra montar o seletor)."""
    db = get_session()
    try:
        resultados = (
            db.query(RaceResult)
            .filter(RaceResult.campeonato == CAMPEONATO_ID)
            .order_by(RaceResult.etapa_numero, RaceResult.grid)
            .all()
        )
        return jsonify(
            etapas=[
                {
                    "id": r.id,
                    "etapa_numero": r.etapa_numero,
                    "grid": r.grid,
                    "kartodromo": r.kartodromo,
                    "data_hora": r.data_hora.isoformat() if r.data_hora else None,
                    "qtd_pilotos": len(r.entradas),
                }
                for r in resultados
            ]
        )
    finally:
        db.close()


@copa_bp.route("/etapas/<resultado_id>", methods=["GET"])
def detalhe_etapa(resultado_id):
    db = get_session()
    try:
        r = db.query(RaceResult).filter(
            RaceResult.id == resultado_id, RaceResult.campeonato == CAMPEONATO_ID
        ).first()
        if not r:
            return jsonify(error="Etapa não encontrada."), 404
        entradas = sorted(r.entradas, key=lambda e: (e.posicao is None, e.posicao))
        inscritos = _nomes_inscritos(db)
        return jsonify(
            etapa_numero=r.etapa_numero,
            grid=r.grid,
            kartodromo=r.kartodromo,
            data_hora=r.data_hora.isoformat() if r.data_hora else None,
            pilotos=[
                {
                    "posicao": e.posicao,
                    "nome_piloto": e.nome_piloto,
                    "numero_kart": e.numero_kart,
                    "pole_position": e.pole_position,
                    "volta_mais_rapida": e.volta_mais_rapida,
                    "penalidade_pontos": e.penalidade_pontos,
                    "inscrito": e.nome_piloto.strip().lower() in inscritos,
                }
                for e in entradas
            ],
        )
    finally:
        db.close()


@copa_bp.route("/classificacao", methods=["GET"])
def classificacao():
    """Classificação geral do campeonato, já com fator de grid, bônus,
    penalidades e os 2 descartes aplicados."""
    db = get_session()
    try:
        resultados = (
            db.query(RaceResult).filter(RaceResult.campeonato == CAMPEONATO_ID).all()
        )
        inscritos = _nomes_inscritos(db)

        # pontos_por_piloto[chave] = {"nome":..., "por_etapa": {etapa: pontos}, "vitorias":n, "p2":n, "p3":n}
        pilotos: dict[str, dict] = {}

        for r in resultados:
            # só conta, pro fator de grid B/C, quem de fato está inscrito no
            # campeonato — um convidado/avulso na bateria não deve "inflar"
            # a pontuação proporcional de quem é do campeonato.
            qtd = sum(1 for e in r.entradas if e.nome_piloto.strip().lower() in inscritos)
            fator = _fator_grid(r.grid, qtd)
            for e in r.entradas:
                nome_norm = e.nome_piloto.strip().lower()
                if nome_norm not in inscritos:
                    continue  # participou da bateria, mas não é do campeonato
                chave = e.linked_user_id or f"nome:{nome_norm}"
                info = pilotos.setdefault(
                    chave,
                    {"nome": e.nome_piloto, "usuario_id": e.linked_user_id,
                     "por_etapa": {}, "vitorias": 0, "p2": 0, "p3": 0},
                )
                base = PONTOS_POSICAO.get(e.posicao, 0)
                bonus = (1 if e.pole_position else 0) + (1 if e.volta_mais_rapida else 0)
                pontos_etapa = (base + bonus) * fator - (e.penalidade_pontos or 0)
                # se o piloto já tiver pontos nessa etapa (outro grid, raro),
                # soma — não deveria acontecer normalmente.
                info["por_etapa"][r.etapa_numero] = info["por_etapa"].get(r.etapa_numero, 0) + pontos_etapa
                if e.posicao == 1:
                    info["vitorias"] += 1
                elif e.posicao == 2:
                    info["p2"] += 1
                elif e.posicao == 3:
                    info["p3"] += 1

        etapas_lancadas = sorted({r.etapa_numero for r in resultados if r.etapa_numero})

        # pole de cada etapa (inclui convidados, sinalizados)
        poles = {}
        for r in resultados:
            for e in r.entradas:
                if e.pole_position and r.etapa_numero not in poles:
                    poles[r.etapa_numero] = {
                        "etapa": r.etapa_numero,
                        "nome_piloto": e.nome_piloto,
                        "inscrito": e.nome_piloto.strip().lower() in inscritos,
                    }

        linhas = []
        for info in pilotos.values():
            # ausência conta como 0 e é a primeira a ser descartada
            valores = {n: info["por_etapa"].get(n) for n in etapas_lancadas}
            efetivos = {n: (v if v is not None else 0) for n, v in valores.items()}
            descartes = min(NUM_DESCARTES, max(0, len(etapas_lancadas) - 1))
            ordem = sorted(efetivos, key=lambda n: (efetivos[n], 0 if valores[n] is None else 1, n))
            descartadas = ordem[:descartes]
            total = sum(v for n, v in efetivos.items() if n not in descartadas)
            linhas.append(
                {
                    "nome_piloto": info["nome"],
                    "usuario_id": info["usuario_id"],
                    "etapas_disputadas": len(info["por_etapa"]),
                    "descartes_aplicados": descartes,
                    "pontos_por_etapa": {str(n): (round(v, 2) if v is not None else None) for n, v in valores.items()},
                    "etapas_descartadas": descartadas,
                    "pontos_total": round(total, 2),
                    "pontos_bruto": round(sum(efetivos.values()), 2),
                    "vitorias": info["vitorias"],
                    "p2": info["p2"],
                    "p3": info["p3"],
                }
            )

        linhas.sort(key=lambda r: (-r["pontos_total"], -r["vitorias"], -r["p2"], -r["p3"], r["nome_piloto"]))
        for i, r in enumerate(linhas, start=1):
            r["posicao"] = i
        return jsonify(classificacao=linhas, etapas=etapas_lancadas, poles=[poles[k] for k in sorted(poles)])
    finally:
        db.close()
