"""
Cadastro, login e sessão de usuário (Flask-Login + cookie de sessão).
"""
from __future__ import annotations

import os
import re
from functools import wraps

from flask import Blueprint, jsonify, request
from flask_login import (
    LoginManager,
    current_user,
    login_required,
    login_user,
    logout_user,
)

from .models import User, get_session

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")
login_manager = LoginManager()

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SENHA_MIN = 8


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

    @login_manager.unauthorized_handler
    def unauthorized():
        return jsonify(error="Faça login para continuar."), 401


@auth_bp.route("/registrar", methods=["POST"])
def registrar():
    data = request.get_json(silent=True) or {}
    nome = (data.get("nome") or "").strip()
    email = (data.get("email") or "").strip().lower()
    senha = data.get("senha") or ""

    if not nome or not email or not senha:
        return jsonify(error="Preencha nome, e-mail e senha."), 400
    if not EMAIL_RE.match(email):
        return jsonify(error="E-mail inválido."), 400
    if len(senha) < SENHA_MIN:
        return jsonify(error=f"A senha precisa ter pelo menos {SENHA_MIN} caracteres."), 400

    db = get_session()
    try:
        if db.query(User).filter_by(email=email).first():
            return jsonify(error="Já existe uma conta com esse e-mail."), 409

        # o primeiro cadastro do sistema (ou e-mail em ADMIN_EMAILS) vira administrador
        primeiro = db.query(User).count() == 0
        papel = "admin" if (primeiro or email in _emails_admin()) else "piloto"
        user = User(nome=nome, email=email, papel=papel)
        user.set_senha(senha)
        db.add(user)
        db.commit()
        login_user(user, remember=True)
        return jsonify(usuario=user.to_public_dict())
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
        return jsonify(usuario=user.to_public_dict())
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
