"""
Modelos de banco de dados da plataforma multiusuário.

Usa SQLAlchemy puro (sem depender de Flask-SQLAlchemy) para ficar fácil de
testar fora do Flask também. `init_db(app)` liga tudo à aplicação Flask.

Banco por padrão: SQLite num arquivo local (bom pra testar). Em produção
(Render), defina a variável de ambiente DATABASE_URL apontando para um
Postgres de verdade — o SQLite local do Render free tier é apagado a cada
deploy/reinício, então ele NÃO serve para guardar usuários/rankings de forma
permanente. Isso está documentado no DEPLOY.md.
"""
from __future__ import annotations

import datetime as dt
import os
import uuid

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
)
from flask_login import UserMixin
from sqlalchemy.orm import declarative_base, relationship, scoped_session, sessionmaker
from werkzeug.security import check_password_hash, generate_password_hash

Base = declarative_base()


def _uid() -> str:
    return uuid.uuid4().hex


def now() -> dt.datetime:
    return dt.datetime.utcnow()


class User(Base, UserMixin):
    __tablename__ = "users"

    id = Column(String, primary_key=True, default=_uid)
    nome = Column(String, nullable=False)
    email = Column(String, nullable=False, unique=True, index=True)
    senha_hash = Column(String, nullable=False)
    papel = Column(String, nullable=False, default="piloto", server_default="piloto")  # "admin" | "piloto"
    telefone = Column(String, nullable=True)  # só dígitos com DDD, ex.: 62999998888
    trocar_senha = Column(Boolean, nullable=False, default=False, server_default="false")  # senha temporária: exige trocar
    criado_em = Column(DateTime, default=now)

    sessoes = relationship("TelemetrySession", back_populates="usuario", cascade="all, delete-orphan")
    resultados_enviados = relationship("RaceResult", back_populates="enviado_por", cascade="all, delete-orphan")

    def set_senha(self, senha: str) -> None:
        self.senha_hash = generate_password_hash(senha)

    def checar_senha(self, senha: str) -> bool:
        return check_password_hash(self.senha_hash, senha)

    def to_public_dict(self) -> dict:
        return {
            "id": self.id, "nome": self.nome, "email": self.email, "papel": self.papel or "piloto",
            "telefone": self.telefone or "", "trocar_senha": bool(self.trocar_senha),
        }


class TelemetrySession(Base):
    """Uma sessão de telemetria (.xrk convertido) pertencente a um usuário."""

    __tablename__ = "telemetry_sessions"

    id = Column(String, primary_key=True, default=_uid)
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    apelido = Column(String, nullable=True)
    pista = Column(String, nullable=True)
    categoria = Column(String, nullable=True)
    arquivo_original = Column(String, nullable=True)
    data_sessao = Column(DateTime, nullable=True)
    melhor_volta_s = Column(Float, nullable=True)
    numero_voltas = Column(Integer, nullable=True)
    # JSON completo (o mesmo payload que o dashboard usa: voltas, setores, GPS, etc.)
    dados_json = Column(Text, nullable=False)
    criado_em = Column(DateTime, default=now)

    usuario = relationship("User", back_populates="sessoes")


class Kart(Base):
    """Identifica um kart de aluguel (rental) dentro de um kartódromo, para o
    ranking de karts mais rápidos/mais lentos."""

    __tablename__ = "karts"

    id = Column(String, primary_key=True, default=_uid)
    kartodromo = Column(String, nullable=False, index=True)
    numero = Column(String, nullable=False)
    apelido = Column(String, nullable=True)

    __table_args__ = ()


class CopaInscrito(Base):
    """Piloto inscrito oficialmente num campeonato (ex.: Copa Fox Racing
    2027) — usado pra identificar, num boletim de bateria, quem conta ponto
    no campeonato e quem é convidado/avulso."""

    __tablename__ = "copa_inscritos"

    id = Column(String, primary_key=True, default=_uid)
    campeonato = Column(String, nullable=False, index=True)
    nome = Column(String, nullable=False)
    user_id = Column(String, ForeignKey("users.id"), nullable=True)
    ativo = Column(Boolean, default=True)
    criado_em = Column(DateTime, default=now)


class RaceResult(Base):
    """Uma planilha/boletim de resultado (treino ou corrida oficial) enviada
    por um usuário — foto, PDF ou Word — com os dados extraídos (por IA ou
    confirmados manualmente)."""

    __tablename__ = "race_results"

    id = Column(String, primary_key=True, default=_uid)
    enviado_por_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    kartodromo = Column(String, nullable=True)
    categoria = Column(String, nullable=True)
    data_hora = Column(DateTime, nullable=True)
    tipo_evento = Column(String, default="treino")  # treino | corrida_oficial
    arquivo_original_nome = Column(String, nullable=True)
    origem = Column(String, nullable=True)  # imagem | pdf | docx
    status = Column(String, default="pendente")  # pendente | confirmado
    criado_em = Column(DateTime, default=now)

    # Preenchido apenas quando esse boletim é o resultado oficial de uma etapa
    # de um campeonato (ex.: Copa Fox Racing) — None para treinos/karts avulsos.
    campeonato = Column(String, nullable=True, index=True)
    etapa_numero = Column(Integer, nullable=True)
    grid = Column(String, nullable=True)  # A | B | C

    enviado_por = relationship("User", back_populates="resultados_enviados")
    entradas = relationship("RaceResultEntry", back_populates="resultado", cascade="all, delete-orphan")


class RaceResultEntry(Base):
    """Uma linha (um piloto) dentro de um RaceResult."""

    __tablename__ = "race_result_entries"

    id = Column(String, primary_key=True, default=_uid)
    race_result_id = Column(String, ForeignKey("race_results.id"), nullable=False, index=True)
    posicao = Column(Integer, nullable=True)
    numero_kart = Column(String, nullable=True)
    nome_piloto = Column(String, nullable=False)
    linked_user_id = Column(String, ForeignKey("users.id"), nullable=True)
    melhor_volta_s = Column(Float, nullable=True)
    tempo_total_s = Column(Float, nullable=True)
    gap_s = Column(Float, nullable=True)
    intervalo_s = Column(Float, nullable=True)
    ultima_volta_s = Column(Float, nullable=True)
    total_voltas = Column(Integer, nullable=True)
    velocidade_media = Column(Float, nullable=True)
    uf = Column(String, nullable=True)

    # Específico de etapas de campeonato (Copa Fox Racing)
    pole_position = Column(Boolean, default=False)
    volta_mais_rapida = Column(Boolean, default=False)
    penalidade_pontos = Column(Integer, default=0)  # pontos a descontar (ex.: art. 4.9)

    resultado = relationship("RaceResult", back_populates="entradas")


# ---------------------------------------------------------------------------
# Engine / sessão
# ---------------------------------------------------------------------------

_engine = None
_SessionLocal = None


def _database_url() -> str:
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        # fallback local — arquivo sqlite ao lado do pacote
        db_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "kart_platform.db")
        return f"sqlite:///{db_path}"
    # Aceita postgres://, postgresql:// ou postgresql+qualquercoisa:// e usa sempre o
    # driver psycopg2 (o que está instalado no servidor).
    url = url.strip("'\"")
    import re
    url = re.sub(r"^postgres(ql)?(\+\w+)?://", "postgresql+psycopg2://", url)
    return url


def init_db():
    global _engine, _SessionLocal
    if _engine is not None:
        return
    url = _database_url()
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    _engine = create_engine(url, connect_args=connect_args)
    Base.metadata.create_all(_engine)
    # bancos criados antes de certos campos: acrescenta as colunas sem perder dados
    try:
        from sqlalchemy import inspect, text
        cols = [c["name"] for c in inspect(_engine).get_columns("users")]
        extras = {
            "papel": "VARCHAR NOT NULL DEFAULT 'piloto'",
            "telefone": "VARCHAR",
            "trocar_senha": "BOOLEAN NOT NULL DEFAULT false",
        }
        for nome_col, ddl in extras.items():
            if nome_col not in cols:
                try:
                    with _engine.begin() as conn:
                        conn.execute(text(f"ALTER TABLE users ADD COLUMN {nome_col} {ddl}"))
                except Exception:
                    pass
    except Exception:
        pass
    _SessionLocal = scoped_session(sessionmaker(bind=_engine, autoflush=False, autocommit=False))


def get_session():
    if _SessionLocal is None:
        init_db()
    return _SessionLocal()
