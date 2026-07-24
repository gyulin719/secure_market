import re

from flask_wtf import FlaskForm
from wtforms import PasswordField, StringField, SubmitField, TextAreaField
from wtforms.validators import DataRequired, Email, EqualTo, Length, ValidationError

from app.models import User
from app.security import USERNAME_RE, normalize_identifier


COMMON_PASSWORDS = {
    "password",
    "password123",
    "123456789012",
    "qwertyuiop12",
    "adminadmin123",
}


def validate_strong_password(_form, field):
    password = field.data or ""
    if len(password) < 12 or len(password) > 128:
        raise ValidationError("비밀번호는 12자 이상 128자 이하여야 합니다.")
    categories = sum(
        bool(pattern.search(password))
        for pattern in (re.compile(r"[a-z]"), re.compile(r"[A-Z]"), re.compile(r"\d"), re.compile(r"[^A-Za-z0-9]"))
    )
    if categories < 3:
        raise ValidationError("영문 대문자·소문자·숫자·특수문자 중 3종류 이상을 포함하세요.")
    if password.casefold() in COMMON_PASSWORDS:
        raise ValidationError("너무 흔한 비밀번호는 사용할 수 없습니다.")


class RegisterForm(FlaskForm):
    username = StringField("아이디", validators=[DataRequired(), Length(min=3, max=30)])
    email = StringField("이메일", validators=[DataRequired(), Email(), Length(max=254)])
    password = PasswordField("비밀번호", validators=[DataRequired(), validate_strong_password])
    password_confirm = PasswordField("비밀번호 확인", validators=[DataRequired(), EqualTo("password")])
    submit = SubmitField("회원가입")

    def validate_username(self, field):
        if not USERNAME_RE.fullmatch(field.data or ""):
            raise ValidationError("아이디는 영문, 숫자, 밑줄만 사용해 3~30자로 입력하세요.")
        normalized = normalize_identifier(field.data)
        if User.query.filter_by(username_normalized=normalized).first():
            raise ValidationError("이미 사용 중인 아이디입니다.")

    def validate_email(self, field):
        normalized = normalize_identifier(field.data)
        if User.query.filter_by(email_normalized=normalized).first():
            raise ValidationError("이미 사용 중인 이메일입니다.")


class LoginForm(FlaskForm):
    username = StringField("아이디", validators=[DataRequired(), Length(max=30)])
    password = PasswordField("비밀번호", validators=[DataRequired(), Length(max=128)])
    submit = SubmitField("로그인")


class ProfileForm(FlaskForm):
    bio = TextAreaField("소개글", validators=[Length(max=500)])
    profile_submit = SubmitField("소개글 저장")


class PasswordChangeForm(FlaskForm):
    current_password = PasswordField("현재 비밀번호", validators=[DataRequired(), Length(max=128)])
    new_password = PasswordField("새 비밀번호", validators=[DataRequired(), validate_strong_password])
    new_password_confirm = PasswordField("새 비밀번호 확인", validators=[DataRequired(), EqualTo("new_password")])
    password_submit = SubmitField("비밀번호 변경")
