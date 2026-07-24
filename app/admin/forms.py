from flask_wtf import FlaskForm
from wtforms import IntegerField, StringField, SubmitField
from wtforms.validators import DataRequired, Length, NumberRange


class BalanceAdjustmentForm(FlaskForm):
    delta_won = IntegerField("조정 금액", validators=[DataRequired(), NumberRange(min=-1_000_000_000, max=1_000_000_000)])
    reason = StringField("조정 사유", validators=[DataRequired(), Length(min=5, max=300)])
    submit = SubmitField("잔액 조정")
