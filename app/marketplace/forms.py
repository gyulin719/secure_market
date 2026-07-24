from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, FileField
from wtforms import IntegerField, StringField, SubmitField, TextAreaField
from wtforms.validators import DataRequired, Length, NumberRange, Optional


class ProductForm(FlaskForm):
    name = StringField("상품명", validators=[DataRequired(), Length(min=2, max=120)])
    description = TextAreaField("상품 설명", validators=[DataRequired(), Length(min=5, max=2000)])
    price_won = IntegerField("가격(원)", validators=[DataRequired(), NumberRange(min=0, max=1_000_000_000)])
    image = FileField(
        "상품 사진",
        validators=[Optional(), FileAllowed(["jpg", "jpeg", "png", "webp"], "JPG, PNG, WEBP만 업로드할 수 있습니다.")],
    )
    submit = SubmitField("저장")


class ReportForm(FlaskForm):
    reason = TextAreaField("신고 사유", validators=[DataRequired(), Length(min=10, max=1000)])
    submit = SubmitField("신고 제출")
