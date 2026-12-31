"""
Cadastro, login e sessão de usuário (Flask-Login + cookie de sessão).
"""
from __future__ import annotations

import io
import os
import re
import secrets
from functools import wraps

from flask import Blueprint, current_app, jsonify, request, send_file
from flask_login import (
    LoginManager,
    current_user,
    login_required,
    login_user,
    logout_user,
)

from itsdangerous import BadSignature, URLSafeTimedSerializer

from .models import User, get_session

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")
login_manager = LoginManager()

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SENHA_MIN = 8


def normalizar_telefone(bruto: str) -> str | None:
    """Devolve só os dígitos (DDD + número) ou None se não parecer um celular/telefone brasileiro."""
    d = re.sub(r"\D", "", bruto or "")
    if len(d) in (12, 13) and d.startswith("55"):
        d = d[2:]
    if len(d) not in (10, 11):
        return None
    if not (11 <= int(d[:2]) <= 99):
        return None
    if len(d) == 11 and d[2] != "9":
        return None
    return d


# ---- token de acesso (cabeçalho Authorization) ----
# Navegadores de celular (Safari) bloqueiam cookies entre sites diferentes. O site fica na Netlify e o
# servidor na Render, então além do cookie o login devolve um token que o site manda em cada pedido.
TOKEN_VALIDADE = 60 * 60 * 24 * 30  # 30 dias


def _serializador():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="fox-racing-token")


def gerar_token(user: User) -> str:
    # o pedaço da senha faz o token antigo morrer quando a senha é trocada/redefinida
    return _serializador().dumps({"uid": user.id, "pw": (user.senha_hash or "")[-12:]})


def _user_do_token(token: str):
    try:
        dados = _serializador().loads(token, max_age=TOKEN_VALIDADE)
    except BadSignature:
        return None
    db = get_session()
    try:
        user = db.get(User, dados.get("uid"))
        if user and (user.senha_hash or "")[-12:] == dados.get("pw"):
            return user
        return None
    finally:
        db.close()


def _emails_admin() -> set[str]:
    """E-mails que sempre entram como administrador (variável ADMIN_EMAILS, separados por vírgula)."""
    return {e.strip().lower() for e in os.environ.get("ADMIN_EMAILS", "").split(",") if e.strip()}


def admin_required(fn):
    """Só deixa passar usuário logado com papel de administrador."""
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not current_user.is_authenticated:
            return jsonify(error="Faça login para continuar."), 401
        if (current_user.papel or "piloto") != "admin":
            return jsonify(error="Só administradores podem fazer isso."), 403
        return fn(*args, **kwargs)
    return wrapper


def init_login(app):
    login_manager.init_app(app)
    login_manager.session_protection = "strong"

    @login_manager.user_loader
    def load_user(user_id):
        db = get_session()
        try:
            return db.get(User, user_id)
        finally:
            db.close()

    @login_manager.request_loader
    def load_user_from_token(req):
        cab = req.headers.get("Authorization", "")
        if cab.startswith("Bearer "):
            return _user_do_token(cab[7:].strip())
        return None

    @login_manager.unauthorized_handler
    def unauthorized():
        return jsonify(error="Faça login para continuar."), 401


@auth_bp.route("/registrar", methods=["POST"])
def registrar():
    data = request.get_json(silent=True) or {}
    nome = (data.get("nome") or "").strip()
    email = (data.get("email") or "").strip().lower()
    senha = data.get("senha") or ""
    telefone = normalizar_telefone(data.get("telefone"))

    if not nome or not email or not senha:
        return jsonify(error="Preencha nome, e-mail e senha."), 400
    if not EMAIL_RE.match(email):
        return jsonify(error="E-mail inválido."), 400
    if not telefone:
        return jsonify(error="Informe um celular válido com DDD, por exemplo (62) 99999-9999."), 400
    if len(senha) < SENHA_MIN:
        return jsonify(error=f"A senha precisa ter pelo menos {SENHA_MIN} caracteres."), 400

    db = get_session()
    try:
        if db.query(User).filter_by(email=email).first():
            return jsonify(error="Já existe uma conta com esse e-mail."), 409

        # o primeiro cadastro do sistema (ou e-mail em ADMIN_EMAILS) vira administrador
        primeiro = db.query(User).count() == 0
        papel = "admin" if (primeiro or email in _emails_admin()) else "piloto"
        user = User(nome=nome, email=email, papel=papel, telefone=telefone)
        user.set_senha(senha)
        db.add(user)
        db.commit()
        login_user(user, remember=True)
        return jsonify(usuario=user.to_public_dict(), token=gerar_token(user))
    finally:
        db.close()


@auth_bp.route("/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    senha = data.get("senha") or ""

    db = get_session()
    try:
        user = db.query(User).filter_by(email=email).first()
        if not user or not user.checar_senha(senha):
            return jsonify(error="E-mail ou senha incorretos."), 401
        if email in _emails_admin() and user.papel != "admin":
            user.papel = "admin"
            db.commit()
        login_user(user, remember=True)
        return jsonify(usuario=user.to_public_dict(), token=gerar_token(user))
    finally:
        db.close()


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    return jsonify(ok=True)


@auth_bp.route("/me", methods=["GET"])
def me():
    if not current_user.is_authenticated:
        return jsonify(usuario=None)
    return jsonify(usuario=current_user.to_public_dict())


# ---------------- gerenciar usuários (só administrador) ----------------

@auth_bp.route("/usuarios", methods=["GET"])
@admin_required
def listar_usuarios():
    db = get_session()
    try:
        usuarios = db.query(User).order_by(User.criado_em).all()
        return jsonify(usuarios=[u.to_public_dict() for u in usuarios])
    finally:
        db.close()


@auth_bp.route("/usuarios/<user_id>/papel", methods=["POST"])
@admin_required
def mudar_papel(user_id):
    novo = (request.get_json(silent=True) or {}).get("papel")
    if novo not in ("admin", "piloto"):
        return jsonify(error="Papel inválido (use admin ou piloto)."), 400
    db = get_session()
    try:
        alvo = db.get(User, user_id)
        if not alvo:
            return jsonify(error="Usuário não encontrado."), 404
        if alvo.papel == "admin" and novo == "piloto":
            if db.query(User).filter_by(papel="admin").count() <= 1:
                return jsonify(error="Precisa existir pelo menos um administrador."), 400
        alvo.papel = novo
        db.commit()
        return jsonify(usuario=alvo.to_public_dict())
    finally:
        db.close()



# ---------------- perfil da própria pessoa ----------------

@auth_bp.route("/perfil", methods=["POST"])
@login_required
def atualizar_perfil():
    data = request.get_json(silent=True) or {}
    db = get_session()
    try:
        user = db.get(User, current_user.id)
        if "nome" in data:
            nome = (data.get("nome") or "").strip()
            if not nome:
                return jsonify(error="O nome não pode ficar vazio."), 400
            user.nome = nome
        if "telefone" in data:
            tel = normalizar_telefone(data.get("telefone"))
            if not tel:
                return jsonify(error="Informe um celular válido com DDD, por exemplo (62) 99999-9999."), 400
            user.telefone = tel
        if "email" in data:
            novo = (data.get("email") or "").strip().lower()
            if novo != user.email:
                if not EMAIL_RE.match(novo):
                    return jsonify(error="E-mail inválido."), 400
                if not user.checar_senha(data.get("senha_atual") or ""):
                    return jsonify(error="Para trocar o e-mail, digite sua senha atual."), 400
                if db.query(User).filter(User.email == novo, User.id != user.id).first():
                    return jsonify(error="Já existe uma conta com esse e-mail."), 409
                user.email = novo
                if novo in _emails_admin():
                    user.papel = "admin"
        db.commit()
        return jsonify(usuario=user.to_public_dict())
    finally:
        db.close()


@auth_bp.route("/senha", methods=["POST"])
@login_required
def trocar_senha():
    data = request.get_json(silent=True) or {}
    atual = data.get("senha_atual") or ""
    nova = data.get("senha_nova") or ""
    if len(nova) < SENHA_MIN:
        return jsonify(error=f"A senha nova precisa ter pelo menos {SENHA_MIN} caracteres."), 400
    db = get_session()
    try:
        user = db.get(User, current_user.id)
        if not user.checar_senha(atual):
            return jsonify(error="A senha atual está incorreta."), 400
        if atual == nova:
            return jsonify(error="A senha nova precisa ser diferente da atual."), 400
        user.set_senha(nova)
        user.trocar_senha = False
        db.commit()
        return jsonify(usuario=user.to_public_dict(), token=gerar_token(user))
    finally:
        db.close()


# ---------------- ações de administrador sobre outros usuários ----------------

@auth_bp.route("/usuarios/<user_id>/senha-temporaria", methods=["POST"])
@admin_required
def senha_temporaria(user_id):
    db = get_session()
    try:
        alvo = db.get(User, user_id)
        if not alvo:
            return jsonify(error="Usuário não encontrado."), 404
        # sem letras/números parecidos (0/O, 1/l/I) para ficar fácil de digitar
        alfabeto = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKMNPQRSTUVWXYZ23456789"
        temp = "".join(secrets.choice(alfabeto) for _ in range(10))
        alvo.set_senha(temp)
        alvo.trocar_senha = True
        db.commit()
        return jsonify(usuario=alvo.to_public_dict(), senha_temporaria=temp)
    finally:
        db.close()


@auth_bp.route("/usuarios/exportar", methods=["GET"])
@admin_required
def exportar_usuarios():
    from openpyxl import Workbook

    db = get_session()
    try:
        usuarios = db.query(User).order_by(User.criado_em).all()
        wb = Workbook()
        ws = wb.active
        ws.title = "Usuários"
        ws.append(["Nome", "E-mail", "Celular", "Papel", "Cadastro em"])
        for u in usuarios:
            t = u.telefone or ""
            tel = f"({t[:2]}) {t[2:-4]}-{t[-4:]}" if len(t) >= 10 else ""
            ws.append([u.nome, u.email, tel, u.papel or "piloto",
                       u.criado_em.strftime("%d/%m/%Y %H:%M") if u.criado_em else ""])
        for col, larg in zip("ABCDE", (30, 34, 18, 10, 18)):
            ws.column_dimensions[col].width = larg
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        return send_file(buf, as_attachment=True, download_name="usuarios_fox_racing.xlsx",
                         mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    finally:
        db.close()
