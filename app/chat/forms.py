from flask_wtf import FlaskForm
from wtforms import SubmitField, TextAreaField
from wtforms.validators import DataRequired, Length


class MessageForm(FlaskForm):
    body = TextAreaField("메시지", validators=[DataRequired(), Length(min=1, max=1000)])
    submit = SubmitField("전송")
