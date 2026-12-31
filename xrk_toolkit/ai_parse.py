"""
Leitura, por IA, de boletins de resultado (foto, PDF ou Word) no estilo
LapTime/RG Racing — extrai uma lista de linhas (uma por piloto) em JSON.

Precisa da variável de ambiente ANTHROPIC_API_KEY configurada no servidor
(Render -> Environment) para funcionar. Sem ela, o endpoint retorna um erro
claro explicando o que falta — não tenta adivinhar os dados.
"""
from __future__ import annotations

import base64
import io
import json
import os
import re

PROMPT = """\
Você está lendo um boletim/planilha de resultados de uma bateria de kart \
(treino ou corrida). As colunas comuns são: POS (posição), # (número do \
kart), Nome (do piloto), MV (número da melhor volta), TMV (tempo da melhor \
volta), TT (tempo total), Gap (diferença pro líder), INT (diferença pro \
anterior), T.U.V (tempo da última volta), TV (total de voltas), VM \
(velocidade média km/h), UF (estado). Nem todo boletim tem todas as \
colunas — preencha null para o que não existir.

Também pode haver, no topo da imagem, informações gerais: nome do \
kartódromo/evento, categoria, data e hora.

Devolva SOMENTE um JSON (sem markdown, sem texto antes ou depois) no formato:
{
  "kartodromo": string ou null,
  "categoria": string ou null,
  "data_hora": string ISO-8601 ou null,
  "pilotos": [
    {
      "posicao": int ou null,
      "numero_kart": string ou null,
      "nome_piloto": string,
      "melhor_volta_s": float em segundos ou null,
      "tempo_total_s": float em segundos ou null,
      "gap_s": float ou null,
      "intervalo_s": float ou null,
      "ultima_volta_s": float ou null,
      "total_voltas": int ou null,
      "velocidade_media": float ou null,
      "uf": string ou null
    }
  ]
}

Converta todos os tempos pra segundos (ex.: "00:49.839" -> 49.839, \
"00:16:09.910" -> 969.910). Se não conseguir ler um campo com confiança, \
use null em vez de inventar um valor.
"""


class AIParseError(RuntimeError):
    pass


def _tempo_para_segundos(valor):
    """Fallback: converte "HH:MM:SS.mmm" / "MM:SS.mmm" / número em segundos."""
    if valor is None:
        return None
    if isinstance(valor, (int, float)):
        return float(valor)
    s = str(valor).strip()
    if not s:
        return None
    m = re.match(r"^(?:(\d+):)?(?:(\d+):)?(\d+(?:\.\d+)?)$", s)
    if not m:
        try:
            return float(s)
        except ValueError:
            return None
    partes = [p for p in m.groups() if p is not None]
    partes = [float(p) for p in partes]
    segundos = 0.0
    for p in partes:
        segundos = segundos * 60 + p
    return segundos


def _media_type_for(filename: str) -> str:
    ext = (filename or "").rsplit(".", 1)[-1].lower()
    return {
        "png": "image/png",
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "webp": "image/webp",
        "pdf": "application/pdf",
    }.get(ext, "image/png")


def parse_with_claude(file_bytes: bytes, filename: str) -> dict:
    """Envia a imagem/PDF pro modelo de visão da Anthropic e devolve o dict
    já parseado (tempos convertidos pra segundos)."""
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise AIParseError(
            "A leitura automática por IA não está configurada neste servidor "
            '(falta a variável de ambiente ANTHROPIC_API_KEY no Render). '
            "Peça pro administrador adicionar essa chave em Environment, ou "
            "lance os dados manualmente por enquanto."
        )

    try:
        import anthropic
    except ImportError as e:
        raise AIParseError(
            "O pacote 'anthropic' não está instalado no servidor (adicione "
            "'anthropic' em requirements-web.txt)."
        ) from e

    media_type = _media_type_for(filename)
    b64 = base64.standard_b64encode(file_bytes).decode("ascii")

    client = anthropic.Anthropic(api_key=api_key)

    if media_type == "application/pdf":
        doc_block = {
            "type": "document",
            "source": {"type": "base64", "media_type": "application/pdf", "data": b64},
        }
    else:
        doc_block = {
            "type": "image",
            "source": {"type": "base64", "media_type": media_type, "data": b64},
        }

    msg = client.messages.create(
        model="claude-sonnet-4-5",
        max_tokens=4096,
        messages=[
            {
                "role": "user",
                "content": [doc_block, {"type": "text", "text": PROMPT}],
            }
        ],
    )

    texto = "".join(b.text for b in msg.content if getattr(b, "type", None) == "text")
    texto = texto.strip()
    # tira ```json ... ``` se vier
    texto = re.sub(r"^```(?:json)?\s*", "", texto)
    texto = re.sub(r"\s*```$", "", texto)

    try:
        dados = json.loads(texto)
    except json.JSONDecodeError as e:
        raise AIParseError(f"A IA não devolveu um JSON válido: {e}") from e

    for p in dados.get("pilotos", []):
        for campo in (
            "melhor_volta_s",
            "tempo_total_s",
            "gap_s",
            "intervalo_s",
            "ultima_volta_s",
        ):
            if campo in p and not isinstance(p[campo], (int, float, type(None))):
                p[campo] = _tempo_para_segundos(p[campo])

    return dados


def parse_docx_tables(file_bytes: bytes) -> dict | None:
    """Tenta extrair diretamente as tabelas de um .docx (mais confiável que
    IA quando o arquivo já tem dados estruturados, não é uma foto). Retorna
    None se não achar nenhuma tabela com cara de boletim de resultado."""
    try:
        import docx
    except ImportError:
        return None

    document = docx.Document(io.BytesIO(file_bytes))
    if not document.tables:
        return None

    tabela = max(document.tables, key=lambda t: len(t.rows))
    linhas = [[c.text.strip() for c in row.cells] for row in tabela.rows]
    if len(linhas) < 2:
        return None

    cabecalho = [h.lower() for h in linhas[0]]

    def achar_col(*nomes):
        for nome in nomes:
            for i, h in enumerate(cabecalho):
                if nome in h:
                    return i
        return None

    col_pos = achar_col("pos")
    col_num = achar_col("#", "num", "kart")
    col_nome = achar_col("nome", "piloto")
    col_mv_tempo = achar_col("tmv", "melhor volta")
    col_tt = achar_col("tt", "tempo total")
    col_gap = achar_col("gap")
    col_int = achar_col("int")
    col_tuv = achar_col("t.u.v", "tuv", "última volta")
    col_tv = achar_col("tv", "voltas")
    col_vm = achar_col("vm", "velocidade")
    col_uf = achar_col("uf")

    if col_nome is None:
        return None

    pilotos = []
    for linha in linhas[1:]:
        if col_nome >= len(linha) or not linha[col_nome].strip():
            continue

        def pega(col):
            return linha[col].strip() if col is not None and col < len(linha) else None

        pilotos.append(
            {
                "posicao": int(pega(col_pos)) if pega(col_pos) and pega(col_pos).isdigit() else None,
                "numero_kart": pega(col_num),
                "nome_piloto": pega(col_nome),
                "melhor_volta_s": _tempo_para_segundos(pega(col_mv_tempo)),
                "tempo_total_s": _tempo_para_segundos(pega(col_tt)),
                "gap_s": _tempo_para_segundos(pega(col_gap)),
                "intervalo_s": _tempo_para_segundos(pega(col_int)),
                "ultima_volta_s": _tempo_para_segundos(pega(col_tuv)),
                "total_voltas": int(pega(col_tv)) if pega(col_tv) and pega(col_tv).isdigit() else None,
                "velocidade_media": float(pega(col_vm).replace(",", ".")) if pega(col_vm) else None,
                "uf": pega(col_uf),
            }
        )

    if not pilotos:
        return None

    return {"kartodromo": None, "categoria": None, "data_hora": None, "pilotos": pilotos}


def parse_xlsx_nomes(file_bytes: bytes) -> list[str] | None:
    """Tenta extrair diretamente, de uma planilha Excel (.xlsx), a lista de
    nomes de pilotos — procura uma coluna com cara de "nome", ou usa a
    primeira coluna se a planilha tiver só uma. Retorna None se não achar
    nada com confiança (quem chama cai pro fallback por IA)."""
    try:
        import openpyxl
    except ImportError:
        return None

    try:
        wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True, read_only=True)
    except Exception:
        return None

    ws = wb.active
    linhas = [[("" if c is None else str(c).strip()) for c in row] for row in ws.iter_rows(values_only=True)]
    linhas = [linha for linha in linhas if any(v for v in linha)]
    if not linhas:
        return None

    primeira = [v.lower() for v in linhas[0]]
    col_nome = None
    for i, v in enumerate(primeira):
        if any(p in v for p in ("nome", "piloto", "name")):
            col_nome = i
            break

    if col_nome is not None:
        corpo = linhas[1:]
    elif len(linhas[0]) == 1:
        # só uma coluna, sem cabeçalho reconhecível — assume que já são nomes
        col_nome = 0
        corpo = linhas
    else:
        return None

    nomes = []
    for linha in corpo:
        if col_nome < len(linha) and linha[col_nome].strip():
            nomes.append(linha[col_nome].strip())

    return nomes or None


def parse_nomes_com_ia(file_bytes: bytes, filename: str) -> list[str]:
    """Fallback: quando a planilha não tem uma coluna de nome óbvia (layout
    fora do padrão), manda o conteúdo bruto das células pro Claude extrair a
    lista de nomes de pilotos."""
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise AIParseError(
            "Não consegui identificar a coluna de nomes nessa planilha, e a "
            "leitura por IA não está configurada neste servidor (falta "
            "ANTHROPIC_API_KEY no Render). Use o modelo de planilha "
            "sugerido, ou cadastre os pilotos um a um."
        )
    try:
        import anthropic
    except ImportError as e:
        raise AIParseError("O pacote 'anthropic' não está instalado no servidor.") from e

    try:
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True, read_only=True)
        ws = wb.active
        texto_celulas = "\n".join(
            "\t".join("" if c is None else str(c) for c in row)
            for row in ws.iter_rows(values_only=True)
        )
    except Exception as e:
        raise AIParseError(f"Não consegui abrir essa planilha: {e}") from e

    prompt = (
        "O texto abaixo veio de uma planilha (células separadas por tab, uma "
        "linha por linha da planilha) com uma lista de pilotos inscritos num "
        "campeonato de kart. Pode ter cabeçalho, colunas extras, linhas em "
        "branco etc. Devolva SOMENTE um JSON (sem markdown) no formato "
        '{"nomes": ["Nome Completo 1", "Nome Completo 2", ...]}, com um nome '
        "por piloto, sem duplicar e sem incluir cabeçalhos/linhas vazias.\n\n"
        f"Planilha:\n{texto_celulas}"
    )

    client = anthropic.Anthropic(api_key=api_key)
    msg = client.messages.create(
        model="claude-sonnet-4-5",
        max_tokens=4096,
        messages=[{"role": "user", "content": prompt}],
    )
    texto = "".join(b.text for b in msg.content if getattr(b, "type", None) == "text").strip()
    texto = re.sub(r"^```(?:json)?\s*", "", texto)
    texto = re.sub(r"\s*```$", "", texto)
    try:
        dados = json.loads(texto)
    except json.JSONDecodeError as e:
        raise AIParseError(f"A IA não devolveu um JSON válido: {e}") from e
    return [n.strip() for n in dados.get("nomes", []) if n and n.strip()]
