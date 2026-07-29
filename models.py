from datetime import datetime, timezone

from sqlalchemy.dialects.postgresql import JSONB

from extensions import db

DEAL_COLOR_CLASSES = {
    "red": "bg-machassan-red text-white",
    "black": "bg-black text-white",
    "yellow": "bg-machassan-yellow text-black",
}

STATUS_CLASSES = {
    "Delivered": "bg-green-100 text-green-700",
    "On the way": "bg-machassan-yellow/20 text-amber-700",
    "Preparing": "bg-machassan-yellow/20 text-amber-700",
    "Order placed": "bg-machassan-yellow/20 text-amber-700",
    "Cancelled": "bg-gray-200 text-gray-600",
}

STATUS_SEQUENCE = ["Order placed", "Preparing", "On the way", "Delivered"]


def _utcnow():
    return datetime.now(timezone.utc)


class Category(db.Model):
    __tablename__ = "category"

    id = db.Column(db.Integer, primary_key=True)
    slug = db.Column(db.String(50), unique=True, nullable=False)
    name = db.Column(db.String(100), nullable=False)
    icon = db.Column(db.String(10), nullable=False)
    display_order = db.Column(db.Integer, nullable=False, default=0)

    def to_dict(self):
        return {"id": self.slug, "name": self.name, "icon": self.icon}


class Product(db.Model):
    __tablename__ = "product"

    id = db.Column(db.Integer, primary_key=True)
    slug = db.Column(db.String(50), unique=True, nullable=False)
    name = db.Column(db.String(200), nullable=False)
    category_slug = db.Column(db.String(50), db.ForeignKey("category.slug"), nullable=False)
    price = db.Column(db.Numeric(6, 2), nullable=False)
    image = db.Column(db.Text, nullable=False)
    badge = db.Column(db.String(50), nullable=True)
    rating = db.Column(db.Numeric(2, 1), nullable=False, default=0)
    description = db.Column(db.Text, nullable=False)
    long_description = db.Column(db.Text, nullable=False)
    options = db.Column(JSONB, nullable=False, default=dict)

    category = db.relationship("Category")

    def to_dict(self):
        return {
            "id": self.slug,
            "name": self.name,
            "category": self.category_slug,
            "price": float(self.price),
            "image": self.image,
            "badge": self.badge,
            "rating": float(self.rating),
            "description": self.description,
            "long_description": self.long_description,
            "options": self.options,
        }


class Deal(db.Model):
    __tablename__ = "deal"

    id = db.Column(db.Integer, primary_key=True)
    slug = db.Column(db.String(50), unique=True, nullable=False)
    eyebrow = db.Column(db.String(100), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    price = db.Column(db.Numeric(6, 2), nullable=False)
    color = db.Column(db.String(20), nullable=False)
    image = db.Column(db.Text, nullable=True)
    product_slug = db.Column(db.String(50), db.ForeignKey("product.slug"), nullable=True)

    product = db.relationship("Product")
    items = db.relationship("DealItem", backref="deal", cascade="all, delete-orphan", order_by="DealItem.id")

    def to_dict(self):
        return {
            "id": self.slug,
            "eyebrow": self.eyebrow,
            "title": self.title,
            "price": float(self.price),
            "color": self.color,
            "image": self.image,
            "product_slug": self.product_slug,
            "has_items": bool(self.items),
            "classes": DEAL_COLOR_CLASSES.get(self.color, "bg-black text-white"),
        }


class DealItem(db.Model):
    __tablename__ = "deal_item"

    id = db.Column(db.Integer, primary_key=True)
    deal_id = db.Column(db.Integer, db.ForeignKey("deal.id"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey("product.id"), nullable=False)
    qty = db.Column(db.Integer, nullable=False, default=1)

    product = db.relationship("Product")


class User(db.Model):
    __tablename__ = "user"

    id = db.Column(db.Integer, primary_key=True)
    google_sub = db.Column(db.String(255), unique=True, nullable=True)
    email = db.Column(db.String(255), unique=True, nullable=True)
    phone = db.Column(db.String(30), unique=True, nullable=True)
    name = db.Column(db.String(200), nullable=False, default="Machassan Guest")
    address = db.Column(db.Text, nullable=True)
    member_since = db.Column(db.Date, nullable=False, server_default=db.func.current_date())

    cart_items = db.relationship("CartItem", backref="user", cascade="all, delete-orphan")
    orders = db.relationship(
        "Order", backref="user", cascade="all, delete-orphan", order_by="Order.created_at.desc()"
    )

    def to_display_dict(self):
        initials = "".join(w[0] for w in self.name.split()[:2]).upper() if self.name.strip() else "MG"
        return {
            "name": self.name,
            "email": self.email or "",
            "phone": self.phone or "",
            "address": self.address or "",
            "member_since": str(self.member_since.year) if self.member_since else "",
            "initials": initials,
        }


class OtpCode(db.Model):
    __tablename__ = "otp_code"

    id = db.Column(db.Integer, primary_key=True)
    contact_type = db.Column(db.String(10), nullable=False)
    contact_value = db.Column(db.String(255), nullable=False)
    code = db.Column(db.String(6), nullable=False)
    expires_at = db.Column(db.DateTime(timezone=True), nullable=False)
    consumed = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_utcnow)

    @classmethod
    def is_valid(cls, contact_type, contact_value, entered_code):
        row = (
            cls.query.filter_by(
                contact_type=contact_type, contact_value=contact_value, consumed=False
            )
            .order_by(cls.created_at.desc())
            .first()
        )
        if row is None:
            return None
        if row.code != entered_code:
            return None
        if row.expires_at < _utcnow():
            return None
        return row


class CartItem(db.Model):
    __tablename__ = "cart_item"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey("product.id"), nullable=False)
    qty = db.Column(db.Integer, nullable=False, default=1)
    selected_size = db.Column(db.String(50), nullable=True)
    selected_extras = db.Column(JSONB, nullable=False, default=list)
    unit_price = db.Column(db.Numeric(6, 2), nullable=False)
    notes = db.Column(db.String(280), nullable=True)

    product = db.relationship("Product")

    def to_dict(self):
        options = ([self.selected_size] if self.selected_size else []) + list(self.selected_extras or [])
        unit_price = float(self.unit_price)
        return {
            "id": self.id,
            "product_id": self.product.slug,
            "name": self.product.name,
            "image": self.product.image,
            "unit_price": unit_price,
            "qty": self.qty,
            "options": options,
            "notes": self.notes,
            "line_total": round(unit_price * self.qty, 2),
        }


class Order(db.Model):
    __tablename__ = "order"

    id = db.Column(db.Integer, primary_key=True)
    order_number = db.Column(db.String(20), unique=True, nullable=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="Order placed")
    delivery_name = db.Column(db.String(200), nullable=False)
    delivery_address = db.Column(db.Text, nullable=False)
    delivery_phone = db.Column(db.String(30), nullable=False)
    payment_method = db.Column(db.String(20), nullable=False)
    subtotal = db.Column(db.Numeric(8, 2), nullable=False)
    delivery_fee = db.Column(db.Numeric(6, 2), nullable=False)
    tax = db.Column(db.Numeric(8, 2), nullable=False)
    total = db.Column(db.Numeric(8, 2), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_utcnow)

    items = db.relationship("OrderItem", backref="order", cascade="all, delete-orphan")

    def to_dict(self):
        items_summary = ", ".join(
            f"{item.qty}x {item.product_name}" for item in self.items[:3]
        )
        return {
            "id": self.order_number,
            "date": self.created_at.date().isoformat(),
            "items_summary": items_summary,
            "total": float(self.total),
            "status": self.status,
            "status_classes": STATUS_CLASSES.get(self.status, "bg-gray-200 text-gray-600"),
        }

    def to_display_dict(self):
        return {
            "order_number": self.order_number,
            "status": self.status,
            "created_at": self.created_at,
            "delivery_name": self.delivery_name,
            "delivery_address": self.delivery_address,
            "delivery_phone": self.delivery_phone,
            "subtotal": float(self.subtotal),
            "delivery_fee": float(self.delivery_fee),
            "tax": float(self.tax),
            "total": float(self.total),
        }


class OrderItem(db.Model):
    __tablename__ = "order_item"

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("order.id"), nullable=False)
    product_id = db.Column(
        db.Integer, db.ForeignKey("product.id", ondelete="SET NULL"), nullable=True
    )
    product_name = db.Column(db.String(200), nullable=False)
    product_image = db.Column(db.Text, nullable=False)
    unit_price = db.Column(db.Numeric(6, 2), nullable=False)
    qty = db.Column(db.Integer, nullable=False)
    selected_size = db.Column(db.String(50), nullable=True)
    selected_extras = db.Column(JSONB, nullable=False, default=list)
    notes = db.Column(db.String(280), nullable=True)

    def to_display_dict(self):
        return {
            "name": self.product_name,
            "image": self.product_image,
            "qty": self.qty,
            "notes": self.notes,
            "line_total": round(float(self.unit_price) * self.qty, 2),
        }
