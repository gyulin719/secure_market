from flask import flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user
from werkzeug.security import check_password_hash, generate_password_hash
from sqlalchemy.exc import IntegrityError

from app.extensions import db, limiter
from app.models import User, UserStatus
from app.security import is_safe_next_url, normalize_identifier

from . import bp
from .forms import LoginForm, PasswordChangeForm, ProfileForm, RegisterForm


@bp.route("/register", methods=["GET", "POST"])
@limiter.limit("8 per hour")
def register():
    if current_user.is_authenticated:
        return redirect(url_for("marketplace.index"))
    form = RegisterForm()
    if form.validate_on_submit():
        user = User(
            username=form.username.data.strip(),
            username_normalized=normalize_identifier(form.username.data),
            email=form.email.data.strip(),
            email_normalized=normalize_identifier(form.email.data),
            password_hash=generate_password_hash(form.password.data, method="scrypt"),
            status=UserStatus.ACTIVE,
        )
        db.session.add(user)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            flash("이미 사용 중인 아이디 또는 이메일입니다.", "danger")
            return render_template("auth/register.html", form=form), 409
        flash("회원가입이 완료되었습니다. 로그인해 주세요.", "success")
        return redirect(url_for("auth.login"))
    return render_template("auth/register.html", form=form)


@bp.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute")
def login():
    if current_user.is_authenticated:
        return redirect(url_for("marketplace.index"))
    form = LoginForm()
    if form.validate_on_submit():
        normalized = normalize_identifier(form.username.data)
        user = User.query.filter_by(username_normalized=normalized).first()
        valid = bool(user and check_password_hash(user.password_hash, form.password.data))
        if not valid or user.status != UserStatus.ACTIVE:
            flash("아이디 또는 비밀번호가 올바르지 않습니다.", "danger")
            return render_template("auth/login.html", form=form), 401

        session.clear()
        login_user(user, remember=False, fresh=True)
        session["session_version"] = user.session_version
        session.permanent = True
        next_url = request.args.get("next")
        return redirect(next_url if is_safe_next_url(next_url) else url_for("marketplace.index"))
    return render_template("auth/login.html", form=form)


@bp.post("/logout")
@login_required
def logout():
    logout_user()
    session.clear()
    flash("로그아웃되었습니다.", "success")
    return redirect(url_for("marketplace.index"))


@bp.route("/mypage", methods=["GET", "POST"])
@login_required
def mypage():
    profile_form = ProfileForm(prefix="profile")
    password_form = PasswordChangeForm(prefix="password")

    if request.method == "GET":
        profile_form.bio.data = current_user.bio

    if profile_form.profile_submit.data and profile_form.validate_on_submit():
        current_user.bio = (profile_form.bio.data or "").strip()
        db.session.commit()
        flash("소개글을 저장했습니다.", "success")
        return redirect(url_for("auth.mypage"))

    if password_form.password_submit.data and password_form.validate_on_submit():
        if not check_password_hash(current_user.password_hash, password_form.current_password.data):
            password_form.current_password.errors.append("현재 비밀번호가 올바르지 않습니다.")
        else:
            current_user.password_hash = generate_password_hash(password_form.new_password.data, method="scrypt")
            current_user.session_version += 1
            db.session.commit()
            session["session_version"] = current_user.session_version
            flash("비밀번호를 변경했습니다. 다른 로그인 세션은 만료되었습니다.", "success")
            return redirect(url_for("auth.mypage"))

    return render_template(
        "auth/mypage.html",
        profile_form=profile_form,
        password_form=password_form,
    )
