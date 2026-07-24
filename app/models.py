from __future__ import annotations

from datetime import datetime, timezone

from flask_login import UserMixin
from sqlalchemy import CheckConstraint, Index, UniqueConstraint

from .extensions import db


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UserRole:
    USER = "user"
    ADMIN = "admin"


class UserStatus:
    ACTIVE = "active"
    SUSPENDED = "suspended"
    DORMANT = "dormant"
    DELETED = "deleted"

    ALL = (ACTIVE, SUSPENDED, DORMANT, DELETED)


class ProductStatus:
    ACTIVE = "active"
    SOLD = "sold"
    BLOCKED = "blocked"
    DELETED = "deleted"

    ALL = (ACTIVE, SOLD, BLOCKED, DELETED)


class ReportStatus:
    OPEN = "open"
    RESOLVED = "resolved"
    REJECTED = "rejected"

    ALL = (OPEN, RESOLVED, REJECTED)


class ReportTarget:
    USER = "user"
    PRODUCT = "product"


class MessageChannel:
    GLOBAL = "global"
    DIRECT = "direct"


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(30), nullable=False)
    username_normalized = db.Column(db.String(30), nullable=False, unique=True, index=True)
    email = db.Column(db.String(254), nullable=False)
    email_normalized = db.Column(db.String(254), nullable=False, unique=True, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    bio = db.Column(db.String(500), nullable=False, default="")
    role = db.Column(db.String(20), nullable=False, default=UserRole.USER, index=True)
    status = db.Column(db.String(20), nullable=False, default=UserStatus.ACTIVE, index=True)
    balance_won = db.Column(db.BigInteger, nullable=False, default=0)
    session_version = db.Column(db.Integer, nullable=False, default=1)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    products = db.relationship("Product", back_populates="seller", lazy="dynamic")

    __table_args__ = (
        CheckConstraint("balance_won >= 0", name="ck_user_balance_nonnegative"),
        CheckConstraint(
            "status IN ('active', 'suspended', 'dormant', 'deleted')",
            name="ck_user_status",
        ),
        CheckConstraint("role IN ('user', 'admin')", name="ck_user_role"),
    )

    @property
    def is_active(self) -> bool:
        return self.status == UserStatus.ACTIVE

    @property
    def is_admin(self) -> bool:
        return self.role == UserRole.ADMIN


class Product(db.Model):
    __tablename__ = "products"

    id = db.Column(db.Integer, primary_key=True)
    seller_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False, index=True)
    description = db.Column(db.String(2000), nullable=False)
    price_won = db.Column(db.BigInteger, nullable=False)
    image_filename = db.Column(db.String(80), nullable=True)
    status = db.Column(db.String(20), nullable=False, default=ProductStatus.ACTIVE, index=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    seller = db.relationship("User", back_populates="products")

    __table_args__ = (
        CheckConstraint("price_won >= 0", name="ck_product_price_nonnegative"),
        CheckConstraint(
            "status IN ('active', 'sold', 'blocked', 'deleted')",
            name="ck_product_status",
        ),
        Index("ix_products_status_created", "status", "created_at"),
        Index("ix_products_status_price", "status", "price_won"),
    )


class Report(db.Model):
    __tablename__ = "reports"

    id = db.Column(db.Integer, primary_key=True)
    reporter_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    target_type = db.Column(db.String(20), nullable=False, index=True)
    target_user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True, index=True)
    target_product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="RESTRICT"), nullable=True, index=True)
    reason = db.Column(db.String(1000), nullable=False)
    status = db.Column(db.String(20), nullable=False, default=ReportStatus.OPEN, index=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    resolved_at = db.Column(db.DateTime(timezone=True), nullable=True)
    resolved_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    reporter = db.relationship("User", foreign_keys=[reporter_id])
    target_user = db.relationship("User", foreign_keys=[target_user_id])
    target_product = db.relationship("Product", foreign_keys=[target_product_id])
    resolved_by = db.relationship("User", foreign_keys=[resolved_by_id])

    __table_args__ = (
        UniqueConstraint("reporter_id", "target_user_id", name="uq_reporter_target_user"),
        UniqueConstraint("reporter_id", "target_product_id", name="uq_reporter_target_product"),
        CheckConstraint(
            "(target_type = 'user' AND target_user_id IS NOT NULL AND target_product_id IS NULL) "
            "OR (target_type = 'product' AND target_product_id IS NOT NULL AND target_user_id IS NULL)",
            name="ck_report_exact_target",
        ),
        CheckConstraint("status IN ('open', 'resolved', 'rejected')", name="ck_report_status"),
    )


class Message(db.Model):
    __tablename__ = "messages"

    id = db.Column(db.Integer, primary_key=True)
    sender_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    recipient_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True, index=True)
    channel = db.Column(db.String(20), nullable=False, index=True)
    body = db.Column(db.String(1000), nullable=False)
    is_deleted = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, index=True)

    sender = db.relationship("User", foreign_keys=[sender_id])
    recipient = db.relationship("User", foreign_keys=[recipient_id])

    __table_args__ = (
        CheckConstraint(
            "(channel = 'global' AND recipient_id IS NULL) "
            "OR (channel = 'direct' AND recipient_id IS NOT NULL)",
            name="ck_message_channel_recipient",
        ),
        Index("ix_messages_direct_thread", "sender_id", "recipient_id", "created_at"),
    )


class Transfer(db.Model):
    __tablename__ = "transfers"

    id = db.Column(db.Integer, primary_key=True)
    sender_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    recipient_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    amount_won = db.Column(db.BigInteger, nullable=False)
    memo = db.Column(db.String(200), nullable=False, default="")
    request_token = db.Column(db.String(64), nullable=False, unique=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, index=True)

    sender = db.relationship("User", foreign_keys=[sender_id])
    recipient = db.relationship("User", foreign_keys=[recipient_id])

    __table_args__ = (
        CheckConstraint("amount_won > 0", name="ck_transfer_amount_positive"),
        CheckConstraint("sender_id <> recipient_id", name="ck_transfer_different_users"),
    )


class BalanceAdjustment(db.Model):
    __tablename__ = "balance_adjustments"

    id = db.Column(db.Integer, primary_key=True)
    admin_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    delta_won = db.Column(db.BigInteger, nullable=False)
    reason = db.Column(db.String(300), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, index=True)

    admin = db.relationship("User", foreign_keys=[admin_id])
    user = db.relationship("User", foreign_keys=[user_id])

    __table_args__ = (CheckConstraint("delta_won <> 0", name="ck_adjustment_nonzero"),)


class AdminAudit(db.Model):
    __tablename__ = "admin_audits"

    id = db.Column(db.Integer, primary_key=True)
    admin_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    action = db.Column(db.String(80), nullable=False, index=True)
    target_type = db.Column(db.String(40), nullable=False)
    target_id = db.Column(db.String(80), nullable=False)
    details = db.Column(db.String(1000), nullable=False, default="")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, index=True)

    admin = db.relationship("User", foreign_keys=[admin_id])
