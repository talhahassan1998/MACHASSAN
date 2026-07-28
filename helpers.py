from urllib.parse import urlparse

from flask import request, session

from config import Config
from extensions import db
from models import User


def current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    return db.session.get(User, user_id)


def safe_back_url(url):
    if not url:
        return None
    parsed = urlparse(url)
    if parsed.netloc and parsed.netloc != urlparse(request.host_url).netloc:
        return None
    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"
    return path


def compute_summary(cart_items):
    subtotal = round(sum(i["line_total"] for i in cart_items), 2)
    delivery_fee = Config.DELIVERY_FEE if cart_items else 0.0
    tax = round(subtotal * Config.TAX_RATE, 2)
    total = round(subtotal + delivery_fee + tax, 2)
    return {
        "subtotal": subtotal,
        "delivery_fee": delivery_fee,
        "tax": tax,
        "total": total,
    }


def resolve_price(product, size=None, extras=None):
    """Resolve a product's unit price given a selected size label and extra labels.

    Mirrors the pricing logic in app.py's cart_add() so every code path (manual
    UI, voice assistant) charges identically for the same selection.
    """
    options = product.options or {}
    unit_price = float(product.price)

    selected_size = None
    for size_option in options.get("sizes", []):
        if size_option["label"] == size:
            selected_size = size_option["label"]
            unit_price += size_option["delta"]
            break

    extras = extras or []
    selected_extras = []
    for extra_option in options.get("extras", []):
        if extra_option["label"] in extras:
            selected_extras.append(extra_option["label"])
            unit_price += extra_option["price"]

    return selected_size, selected_extras, round(unit_price, 2)
