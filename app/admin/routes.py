from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import func, select, update

from app.extensions import db
from app.models import (
    AdminAudit,
    BalanceAdjustment,
    Message,
    Product,
    ProductStatus,
    Report,
    ReportStatus,
    Transfer,
    User,
    UserStatus,
    utcnow,
)
from app.security import admin_required, write_admin_audit

from . import bp
from .forms import BalanceAdjustmentForm


@bp.get("")
@admin_required
def dashboard():
    counts = {
        "users": db.session.scalar(select(func.count(User.id))),
        "products": db.session.scalar(select(func.count(Product.id))),
        "open_reports": db.session.scalar(select(func.count(Report.id)).where(Report.status == ReportStatus.OPEN)),
        "transfers": db.session.scalar(select(func.count(Transfer.id))),
        "messages": db.session.scalar(select(func.count(Message.id))),
    }
    recent_audits = AdminAudit.query.order_by(AdminAudit.created_at.desc()).limit(20).all()
    return render_template("admin/dashboard.html", counts=counts, recent_audits=recent_audits)


@bp.get("/users")
@admin_required
def users():
    q = (request.args.get("q") or "").strip()[:100]
    page = request.args.get("page", 1, type=int)
    stmt = select(User)
    if q:
        stmt = stmt.where(User.username.contains(q, autoescape=True) | User.email.contains(q, autoescape=True))
    stmt = stmt.order_by(User.created_at.desc())
    pagination = db.paginate(stmt, page=page, per_page=30, max_per_page=50, error_out=False)
    return render_template("admin/users.html", users=pagination.items, pagination=pagination, q=q, statuses=UserStatus.ALL)


@bp.route("/users/<int:user_id>", methods=["GET", "POST"])
@admin_required
def user_detail(user_id: int):
    user = db.session.get(User, user_id)
    if not user:
        abort(404)
    form = BalanceAdjustmentForm(prefix="balance")
    report_count = Report.query.filter_by(target_user_id=user.id).count()
    if form.validate_on_submit():
        if form.delta_won.data == 0:
            form.delta_won.errors.append("0원은 조정할 수 없습니다.")
        else:
            result = db.session.execute(
                update(User)
                .where(User.id == user.id, User.balance_won + form.delta_won.data >= 0)
                .values(balance_won=User.balance_won + form.delta_won.data)
            )
            if result.rowcount != 1:
                db.session.rollback()
                form.delta_won.errors.append("조정 후 잔액은 음수가 될 수 없습니다.")
            else:
                db.session.add(
                    BalanceAdjustment(
                        admin_id=current_user.id,
                        user_id=user.id,
                        delta_won=form.delta_won.data,
                        reason=form.reason.data.strip(),
                    )
                )
                write_admin_audit(
                    "balance_adjust",
                    "user",
                    user.id,
                    {"delta_won": form.delta_won.data, "reason": form.reason.data.strip()},
                )
                db.session.commit()
                flash("잔액을 조정했습니다.", "success")
                return redirect(url_for("admin.user_detail", user_id=user.id))
    return render_template("admin/user_detail.html", user=user, report_count=report_count, form=form)


@bp.post("/users/<int:user_id>/status")
@admin_required
def update_user_status(user_id: int):
    user = db.session.get(User, user_id)
    if not user:
        abort(404)
    new_status = request.form.get("status", "")
    if new_status not in UserStatus.ALL:
        abort(400)
    if user.id == current_user.id and new_status != UserStatus.ACTIVE:
        abort(400)
    old_status = user.status
    user.status = new_status
    if old_status != new_status:
        user.session_version += 1
    write_admin_audit("user_status_change", "user", user.id, {"from": old_status, "to": new_status})
    db.session.commit()
    flash("사용자 상태를 변경했습니다.", "success")
    return redirect(url_for("admin.users"))


@bp.get("/products")
@admin_required
def products():
    page = request.args.get("page", 1, type=int)
    stmt = select(Product).order_by(Product.created_at.desc())
    pagination = db.paginate(stmt, page=page, per_page=30, max_per_page=50, error_out=False)
    return render_template("admin/products.html", products=pagination.items, pagination=pagination, statuses=ProductStatus.ALL)


@bp.post("/products/<int:product_id>/status")
@admin_required
def update_product_status(product_id: int):
    product = db.session.get(Product, product_id)
    if not product:
        abort(404)
    new_status = request.form.get("status", "")
    if new_status not in ProductStatus.ALL:
        abort(400)
    old_status = product.status
    product.status = new_status
    write_admin_audit("product_status_change", "product", product.id, {"from": old_status, "to": new_status})
    db.session.commit()
    flash("상품 상태를 변경했습니다.", "success")
    return redirect(url_for("admin.products"))


@bp.get("/reports")
@admin_required
def reports():
    page = request.args.get("page", 1, type=int)
    status = request.args.get("status", ReportStatus.OPEN)
    stmt = select(Report)
    if status in ReportStatus.ALL:
        stmt = stmt.where(Report.status == status)
    stmt = stmt.order_by(Report.created_at.desc())
    pagination = db.paginate(stmt, page=page, per_page=30, max_per_page=50, error_out=False)
    return render_template("admin/reports.html", reports=pagination.items, pagination=pagination, status=status)


@bp.post("/reports/<int:report_id>/resolve")
@admin_required
def resolve_report(report_id: int):
    report = db.session.get(Report, report_id)
    if not report:
        abort(404)
    action = request.form.get("action")
    if action not in {ReportStatus.RESOLVED, ReportStatus.REJECTED}:
        abort(400)
    report.status = action
    report.resolved_at = utcnow()
    report.resolved_by_id = current_user.id
    write_admin_audit("report_review", "report", report.id, {"status": action})
    db.session.commit()
    flash("신고를 처리했습니다.", "success")
    return redirect(url_for("admin.reports"))


@bp.get("/transfers")
@admin_required
def transfers():
    page = request.args.get("page", 1, type=int)
    stmt = select(Transfer).order_by(Transfer.created_at.desc())
    pagination = db.paginate(stmt, page=page, per_page=50, max_per_page=100, error_out=False)
    return render_template("admin/transfers.html", transfers=pagination.items, pagination=pagination)


@bp.get("/messages")
@admin_required
def messages():
    page = request.args.get("page", 1, type=int)
    stmt = select(Message).order_by(Message.created_at.desc())
    pagination = db.paginate(stmt, page=page, per_page=50, max_per_page=100, error_out=False)
    return render_template("admin/messages.html", messages=pagination.items, pagination=pagination)


@bp.post("/messages/<int:message_id>/delete")
@admin_required
def delete_message(message_id: int):
    message = db.session.get(Message, message_id)
    if not message:
        abort(404)
    message.is_deleted = True
    write_admin_audit("message_delete", "message", message.id, {"channel": message.channel})
    db.session.commit()
    flash("메시지를 삭제 처리했습니다.", "success")
    return redirect(url_for("admin.messages"))
