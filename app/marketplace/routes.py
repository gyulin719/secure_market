from pathlib import Path

from flask import abort, current_app, flash, redirect, render_template, request, send_from_directory, url_for
from flask_login import current_user, login_required
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.extensions import db, limiter
from app.models import (
    Product,
    ProductStatus,
    Report,
    ReportStatus,
    ReportTarget,
    User,
    UserStatus,
)
from app.security import delete_uploaded_image, normalize_identifier, save_validated_image

from . import bp
from .forms import ProductForm, ReportForm


@bp.get("/")
@bp.get("/products")
def index():
    query_text = (request.args.get("q") or "").strip()[:100]
    sort_key = request.args.get("sort", "latest")
    page = request.args.get("page", 1, type=int)

    stmt = (
        select(Product)
        .join(User, Product.seller_id == User.id)
        .where(Product.status == ProductStatus.ACTIVE, User.status == UserStatus.ACTIVE)
    )
    if query_text:
        stmt = stmt.where(
            Product.name.contains(query_text, autoescape=True)
            | Product.description.contains(query_text, autoescape=True)
        )

    sort_map = {
        "latest": Product.created_at.desc(),
        "price_asc": Product.price_won.asc(),
        "price_desc": Product.price_won.desc(),
    }
    stmt = stmt.order_by(sort_map.get(sort_key, sort_map["latest"]), Product.id.desc())
    pagination = db.paginate(stmt, page=page, per_page=12, max_per_page=30, error_out=False)
    return render_template(
        "marketplace/index.html",
        pagination=pagination,
        products=pagination.items,
        q=query_text,
        sort=sort_key,
    )


@bp.get("/uploads/<path:filename>")
def uploaded_image(filename: str):
    if Path(filename).name != filename:
        abort(404)
    return send_from_directory(current_app.config["UPLOAD_FOLDER"], filename, max_age=86400)


@bp.route("/products/new", methods=["GET", "POST"])
@login_required
def create_product():
    form = ProductForm()
    if form.validate_on_submit():
        image_filename = None
        if form.image.data:
            try:
                image_filename = save_validated_image(form.image.data)
            except ValueError as exc:
                form.image.errors.append(str(exc))
                return render_template("marketplace/product_form.html", form=form, title="상품 등록"), 400

        product = Product(
            seller_id=current_user.id,
            name=form.name.data.strip(),
            description=form.description.data.strip(),
            price_won=form.price_won.data,
            image_filename=image_filename,
        )
        db.session.add(product)
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            delete_uploaded_image(image_filename)
            raise
        flash("상품을 등록했습니다.", "success")
        return redirect(url_for("marketplace.product_detail", product_id=product.id))
    return render_template("marketplace/product_form.html", form=form, title="상품 등록")


@bp.get("/products/mine")
@login_required
def my_products():
    products = Product.query.filter_by(seller_id=current_user.id).order_by(Product.created_at.desc()).all()
    return render_template("marketplace/my_products.html", products=products)


def _get_manageable_product(product_id: int) -> Product:
    product = db.session.get(Product, product_id)
    if not product:
        abort(404)
    if product.seller_id != current_user.id and not current_user.is_admin:
        abort(403)
    return product


@bp.route("/products/<int:product_id>/edit", methods=["GET", "POST"])
@login_required
def edit_product(product_id: int):
    product = _get_manageable_product(product_id)
    if product.status == ProductStatus.DELETED:
        abort(404)
    form = ProductForm(obj=product)
    if form.validate_on_submit():
        old_filename = product.image_filename
        new_filename = None
        if form.image.data:
            try:
                new_filename = save_validated_image(form.image.data)
            except ValueError as exc:
                form.image.errors.append(str(exc))
                return render_template("marketplace/product_form.html", form=form, title="상품 수정", product=product), 400

        product.name = form.name.data.strip()
        product.description = form.description.data.strip()
        product.price_won = form.price_won.data
        if new_filename:
            product.image_filename = new_filename
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            delete_uploaded_image(new_filename)
            raise
        if new_filename:
            delete_uploaded_image(old_filename)
        flash("상품 정보를 수정했습니다.", "success")
        return redirect(url_for("marketplace.product_detail", product_id=product.id))
    return render_template("marketplace/product_form.html", form=form, title="상품 수정", product=product)


@bp.post("/products/<int:product_id>/delete")
@login_required
def delete_product(product_id: int):
    product = _get_manageable_product(product_id)
    product.status = ProductStatus.DELETED
    db.session.commit()
    flash("상품을 삭제 처리했습니다.", "success")
    return redirect(url_for("marketplace.my_products"))


@bp.post("/products/<int:product_id>/sold")
@login_required
def mark_sold(product_id: int):
    product = _get_manageable_product(product_id)
    if product.status not in {ProductStatus.ACTIVE, ProductStatus.SOLD}:
        abort(400)
    product.status = ProductStatus.SOLD
    db.session.commit()
    flash("판매 완료로 변경했습니다.", "success")
    return redirect(url_for("marketplace.my_products"))


@bp.get("/products/<int:product_id>")
def product_detail(product_id: int):
    product = db.session.get(Product, product_id)
    if not product:
        abort(404)
    can_manage = current_user.is_authenticated and (current_user.id == product.seller_id or current_user.is_admin)
    if product.status != ProductStatus.ACTIVE and not can_manage:
        abort(404)
    report_count = Report.query.filter_by(target_product_id=product.id).count() if can_manage else None
    return render_template(
        "marketplace/detail.html",
        product=product,
        can_manage=can_manage,
        report_count=report_count,
    )


@bp.get("/profile/<username>")
def profile(username: str):
    user = User.query.filter_by(username_normalized=normalize_identifier(username)).first_or_404()
    if user.status != UserStatus.ACTIVE and not (current_user.is_authenticated and current_user.is_admin):
        abort(404)
    products = Product.query.filter_by(seller_id=user.id, status=ProductStatus.ACTIVE).order_by(Product.created_at.desc()).all()
    return render_template("marketplace/profile.html", profile_user=user, products=products)


@bp.route("/reports/product/<int:product_id>", methods=["GET", "POST"])
@login_required
@limiter.limit("10 per hour")
def report_product(product_id: int):
    product = db.session.get(Product, product_id)
    if not product or product.status == ProductStatus.DELETED:
        abort(404)
    if product.seller_id == current_user.id:
        abort(400)
    form = ReportForm()
    if form.validate_on_submit():
        report = Report(
            reporter_id=current_user.id,
            target_type=ReportTarget.PRODUCT,
            target_product_id=product.id,
            reason=form.reason.data.strip(),
        )
        db.session.add(report)
        try:
            db.session.flush()
            report_count = db.session.scalar(
                select(func.count(Report.id)).where(Report.target_product_id == product.id)
            )
            if report_count >= current_app.config["REPORT_THRESHOLD"]:
                product.status = ProductStatus.BLOCKED
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            flash("이미 이 상품을 신고했습니다.", "warning")
            return redirect(url_for("marketplace.product_detail", product_id=product.id))
        flash("신고를 접수했습니다.", "success")
        return redirect(url_for("marketplace.index"))
    return render_template("marketplace/report_form.html", form=form, target_label=product.name)


@bp.route("/reports/user/<int:user_id>", methods=["GET", "POST"])
@login_required
@limiter.limit("10 per hour")
def report_user(user_id: int):
    user = db.session.get(User, user_id)
    if not user or user.status == UserStatus.DELETED:
        abort(404)
    if user.id == current_user.id or user.is_admin:
        abort(400)
    form = ReportForm()
    if form.validate_on_submit():
        report = Report(
            reporter_id=current_user.id,
            target_type=ReportTarget.USER,
            target_user_id=user.id,
            reason=form.reason.data.strip(),
        )
        db.session.add(report)
        try:
            db.session.flush()
            report_count = db.session.scalar(
                select(func.count(Report.id)).where(Report.target_user_id == user.id)
            )
            if report_count >= current_app.config["REPORT_THRESHOLD"]:
                user.status = UserStatus.DORMANT
                user.session_version += 1
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            flash("이미 이 사용자를 신고했습니다.", "warning")
            return redirect(url_for("marketplace.profile", username=user.username))
        flash("신고를 접수했습니다.", "success")
        return redirect(url_for("marketplace.index"))
    return render_template("marketplace/report_form.html", form=form, target_label=user.username)
