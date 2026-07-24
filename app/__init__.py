from __future__ import annotations

import os
import secrets
import sqlite3
from pathlib import Path

import click
from flask import Flask, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, logout_user
from sqlalchemy import event
from sqlalchemy.engine import Engine
from werkzeug.security import generate_password_hash

from .extensions import csrf, db, limiter, login_manager
from .models import Product, ProductStatus, User, UserRole, UserStatus
from .security import normalize_identifier


@event.listens_for(Engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record):
    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _load_or_create_secret(instance_path: Path) -> str:
    env_secret = os.getenv("SECRET_KEY")
    if env_secret:
        return env_secret

    secret_file = instance_path / ".secret_key"
    if secret_file.exists():
        return secret_file.read_text(encoding="utf-8").strip()

    secret = secrets.token_urlsafe(48)
    secret_file.write_text(secret, encoding="utf-8")
    try:
        secret_file.chmod(0o600)
    except OSError:
        pass
    return secret


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    instance_path = Path(app.instance_path)
    instance_path.mkdir(parents=True, exist_ok=True)

    max_upload_mb = int(os.getenv("MAX_UPLOAD_MB", "5"))
    app.config.from_mapping(
        SECRET_KEY=_load_or_create_secret(instance_path),
        SQLALCHEMY_DATABASE_URI=os.getenv("DATABASE_URL", "sqlite:///secure_market.db"),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True},
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=_env_bool("SESSION_COOKIE_SECURE", False),
        REMEMBER_COOKIE_HTTPONLY=True,
        REMEMBER_COOKIE_SAMESITE="Lax",
        REMEMBER_COOKIE_SECURE=_env_bool("SESSION_COOKIE_SECURE", False),
        PERMANENT_SESSION_LIFETIME=1800,
        WTF_CSRF_TIME_LIMIT=3600,
        MAX_CONTENT_LENGTH=max_upload_mb * 1024 * 1024,
        UPLOAD_FOLDER=str(instance_path / "uploads"),
        REPORT_THRESHOLD=int(os.getenv("REPORT_THRESHOLD", "3")),
        RATELIMIT_STORAGE_URI=os.getenv("RATELIMIT_STORAGE_URI", "memory://"),
        RATELIMIT_HEADERS_ENABLED=True,
        APP_ENV=os.getenv("APP_ENV", "development"),
    )

    trusted_hosts = [host.strip() for host in os.getenv("TRUSTED_HOSTS", "").split(",") if host.strip()]
    if trusted_hosts:
        app.config["TRUSTED_HOSTS"] = trusted_hosts

    if test_config:
        app.config.update(test_config)

    Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)

    db.init_app(app)
    csrf.init_app(app)
    login_manager.init_app(app)
    limiter.init_app(app)

    login_manager.login_view = "auth.login"
    login_manager.login_message = "로그인이 필요합니다."
    login_manager.login_message_category = "warning"

    @login_manager.user_loader
    def load_user(user_id: str):
        try:
            return db.session.get(User, int(user_id))
        except (TypeError, ValueError):
            return None
    
    from .admin import bp as admin_bp
    from .auth import bp as auth_bp
    from .chat import bp as chat_bp
    from .marketplace import bp as marketplace_bp
    from .wallet import bp as wallet_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(marketplace_bp)
    app.register_blueprint(chat_bp)
    app.register_blueprint(wallet_bp)
    app.register_blueprint(admin_bp)

    @app.template_filter("won")
    def won_filter(value):
        return f"{int(value or 0):,}원"

    @app.before_request
    def enforce_account_state():
        if not current_user.is_authenticated:
            return None
        expected_version = session.get("session_version")
        if current_user.status != UserStatus.ACTIVE or expected_version != current_user.session_version:
            logout_user()
            session.clear()
            flash("계정 상태 또는 보안 정보가 변경되어 다시 로그인해야 합니다.", "warning")
            return redirect(url_for("auth.login"))
        return None

    @app.after_request
    def add_security_headers(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self'; "
            "script-src 'self'; object-src 'none'; base-uri 'self'; "
            "frame-ancestors 'none'; form-action 'self'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if request.is_secure:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        if request.blueprint in {"auth", "wallet", "admin", "chat"}:
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(413)
    def too_large(_error):
        return render_template("errors/413.html"), 413

    @app.errorhandler(403)
    def forbidden(_error):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(_error):
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def internal_error(_error):
        db.session.rollback()
        return render_template("errors/500.html"), 500

    @app.cli.command("init-db")
    def init_db_command():
        db.create_all()
        click.echo("데이터베이스 테이블을 생성했습니다.")

    @app.cli.command("create-admin")
    @click.option("--username", prompt=True)
    @click.option("--email", prompt=True)
    @click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
    def create_admin_command(username: str, email: str, password: str):
        db.create_all()
        username_n = normalize_identifier(username)
        email_n = normalize_identifier(email)
        if User.query.filter((User.username_normalized == username_n) | (User.email_normalized == email_n)).first():
            raise click.ClickException("이미 존재하는 아이디 또는 이메일입니다.")
        if len(password) < 12:
            raise click.ClickException("관리자 비밀번호는 12자 이상이어야 합니다.")
        user = User(
            username=username.strip(),
            username_normalized=username_n,
            email=email.strip(),
            email_normalized=email_n,
            password_hash=generate_password_hash(password, method="scrypt"),
            role=UserRole.ADMIN,
            status=UserStatus.ACTIVE,
        )
        db.session.add(user)
        db.session.commit()
        click.echo("관리자 계정을 생성했습니다.")

    @app.cli.command("seed-demo")
    def seed_demo_command():
        db.create_all()
        if User.query.count() > 0:
            raise click.ClickException("빈 데이터베이스에서만 실행하세요.")
        demo_users = []
        for username, email, balance in (
            ("alice", "alice@example.com", 200000),
            ("bob", "bob@example.com", 150000),
            ("charlie", "charlie@example.com", 100000),
        ):
            demo_users.append(
                User(
                    username=username,
                    username_normalized=normalize_identifier(username),
                    email=email,
                    email_normalized=normalize_identifier(email),
                    password_hash=generate_password_hash("DemoPassword!123", method="scrypt"),
                    balance_won=balance,
                )
            )
        db.session.add_all(demo_users)
        db.session.flush()
        db.session.add_all(
            [
                Product(seller_id=demo_users[0].id, name="기계식 키보드", description="사용감이 적은 키보드입니다.", price_won=45000),
                Product(seller_id=demo_users[1].id, name="중고 모니터", description="24인치 FHD 모니터입니다.", price_won=70000),
                Product(seller_id=demo_users[2].id, name="보안 입문 서적", description="필기 없는 깨끗한 책입니다.", price_won=18000),
            ]
        )
        db.session.commit()
        click.echo("데모 계정과 상품을 생성했습니다. 공통 비밀번호: DemoPassword!123")

    return app
