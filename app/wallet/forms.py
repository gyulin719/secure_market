from flask_wtf import FlaskForm
from wtforms import HiddenField, IntegerField, StringField, SubmitField
from wtforms.validators import DataRequired, Length, NumberRange, Optional


class TransferForm(FlaskForm):
    recipient_username = StringField("받는 사용자 아이디", validators=[DataRequired(), Length(min=3, max=30)])
    amount_won = IntegerField("송금 금액(원)", validators=[DataRequired(), NumberRange(min=1, max=1_000_000_000)])
    memo = StringField("메모", validators=[Optional(), Length(max=200)])
    request_token = HiddenField(validators=[DataRequired(), Length(min=20, max=64)])
    submit = SubmitField("송금")
