from flask import abort, flash, redirect, render_template, url_for
from flask_login import current_user, login_required
from sqlalchemy import and_, or_

from app.extensions import db, limiter
from app.models import Message, MessageChannel, User, UserStatus

from . import bp
from .forms import MessageForm


@bp.get("")
@login_required
def chat_index():
    users = (
        User.query.filter(User.status == UserStatus.ACTIVE, User.id != current_user.id)
        .order_by(User.username.asc())
        .limit(200)
        .all()
    )
    return render_template("chat/index.html", users=users)


@bp.route("/global", methods=["GET", "POST"])
@login_required
@limiter.limit("40 per minute")
def global_chat():
    form = MessageForm()
    if form.validate_on_submit():
        message = Message(
            sender_id=current_user.id,
            channel=MessageChannel.GLOBAL,
            body=form.body.data.strip(),
        )
        db.session.add(message)
        db.session.commit()
        return redirect(url_for("chat.global_chat"))
    messages = (
        Message.query.filter_by(channel=MessageChannel.GLOBAL)
        .order_by(Message.created_at.desc())
        .limit(100)
        .all()
    )
    messages.reverse()
    return render_template("chat/global.html", messages=messages, form=form)


@bp.route("/<int:user_id>", methods=["GET", "POST"])
@login_required
@limiter.limit("40 per minute")
def direct_chat(user_id: int):
    other = db.session.get(User, user_id)
    if not other or other.id == current_user.id or other.status != UserStatus.ACTIVE:
        abort(404)
    form = MessageForm()
    if form.validate_on_submit():
        message = Message(
            sender_id=current_user.id,
            recipient_id=other.id,
            channel=MessageChannel.DIRECT,
            body=form.body.data.strip(),
        )
        db.session.add(message)
        db.session.commit()
        return redirect(url_for("chat.direct_chat", user_id=other.id))

    messages = (
        Message.query.filter(
            Message.channel == MessageChannel.DIRECT,
            or_(
                and_(Message.sender_id == current_user.id, Message.recipient_id == other.id),
                and_(Message.sender_id == other.id, Message.recipient_id == current_user.id),
            ),
        )
        .order_by(Message.created_at.desc())
        .limit(100)
        .all()
    )
    messages.reverse()
    return render_template("chat/direct.html", other=other, messages=messages, form=form)
