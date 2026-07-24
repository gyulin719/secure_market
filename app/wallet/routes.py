from flask import flash, redirect, render_template, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_, update
from sqlalchemy.exc import IntegrityError

from app.extensions import db, limiter
from app.models import Transfer, User, UserStatus
from app.security import generate_request_token, normalize_identifier

from . import bp
from .forms import TransferForm


@bp.get("")
@login_required
def wallet_index():
    transfers = (
        Transfer.query.filter(or_(Transfer.sender_id == current_user.id, Transfer.recipient_id == current_user.id))
        .order_by(Transfer.created_at.desc())
        .limit(100)
        .all()
    )
    return render_template("wallet/index.html", transfers=transfers)


@bp.route("/transfer", methods=["GET", "POST"])
@login_required
@limiter.limit("12 per minute")
def transfer():
    form = TransferForm()
    if not form.request_token.data:
        form.request_token.data = generate_request_token()

    if form.validate_on_submit():
        existing = Transfer.query.filter_by(request_token=form.request_token.data).first()
        if existing:
            flash("이미 처리된 송금 요청입니다.", "warning")
            return redirect(url_for("wallet.wallet_index"))

        recipient = User.query.filter_by(
            username_normalized=normalize_identifier(form.recipient_username.data),
            status=UserStatus.ACTIVE,
        ).first()
        if not recipient:
            form.recipient_username.errors.append("활성 상태인 사용자를 찾을 수 없습니다.")
        elif recipient.id == current_user.id:
            form.recipient_username.errors.append("본인에게 송금할 수 없습니다.")
        else:
            amount = form.amount_won.data
            try:
                debit = db.session.execute(
                    update(User)
                    .where(User.id == current_user.id, User.balance_won >= amount)
                    .values(balance_won=User.balance_won - amount)
                )
                if debit.rowcount != 1:
                    db.session.rollback()
                    form.amount_won.errors.append("잔액이 부족합니다.")
                    form.request_token.data = generate_request_token()
                    return render_template("wallet/transfer.html", form=form), 400

                db.session.execute(
                    update(User).where(User.id == recipient.id).values(balance_won=User.balance_won + amount)
                )
                db.session.add(
                    Transfer(
                        sender_id=current_user.id,
                        recipient_id=recipient.id,
                        amount_won=amount,
                        memo=(form.memo.data or "").strip(),
                        request_token=form.request_token.data,
                    )
                )
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                flash("중복 요청이 감지되어 송금을 다시 실행하지 않았습니다.", "warning")
                return redirect(url_for("wallet.wallet_index"))
            flash(f"{recipient.username}님에게 {amount:,}원을 송금했습니다.", "success")
            return redirect(url_for("wallet.wallet_index"))

    return render_template("wallet/transfer.html", form=form)
