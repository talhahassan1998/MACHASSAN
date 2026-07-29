import os
import random
import re
from datetime import datetime, timedelta, timezone

import firebase_admin
from firebase_admin import auth as firebase_auth
from firebase_admin import credentials as firebase_credentials
from flask import Flask, abort, flash, redirect, render_template, request, session, url_for
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token

from config import Config
from extensions import db, limiter, migrate
from helpers import compute_summary, current_user, resolve_price, safe_back_url
from models import Category, CartItem, Deal, Order, OrderItem, OtpCode, Product, User, STATUS_SEQUENCE
from notifications import (
    NotificationError,
    send_order_confirmation_email,
    send_order_confirmation_sms,
    send_otp_email,
)
from voice_assistant import voice_bp

app = Flask(__name__)
app.config.from_object(Config)

db.init_app(app)
migrate.init_app(app, db)
limiter.init_app(app)
app.register_blueprint(voice_bp, url_prefix="/api/assistant")

if Config.has_firebase_phone_auth and os.path.exists(Config.FIREBASE_SERVICE_ACCOUNT_PATH):
    firebase_admin.initialize_app(
        firebase_credentials.Certificate(Config.FIREBASE_SERVICE_ACCOUNT_PATH)
    )

ONBOARDING_EXEMPT_ROUTES = {
    "location_picker", "auth", "auth_google", "auth_firebase_phone",
    "otp_verify", "otp_resend", "static",
}


def image_url(path):
    if path.startswith("http://") or path.startswith("https://"):
        return path
    return url_for("static", filename=path)


app.jinja_env.globals["image_url"] = image_url
app.jinja_env.globals["google_maps_api_key"] = Config.GOOGLE_MAPS_API_KEY
app.jinja_env.globals["google_oauth_client_id"] = Config.GOOGLE_OAUTH_CLIENT_ID
app.jinja_env.globals["has_firebase_phone_auth"] = Config.has_firebase_phone_auth
app.jinja_env.globals["firebase_api_key"] = Config.FIREBASE_API_KEY
app.jinja_env.globals["firebase_auth_domain"] = Config.FIREBASE_AUTH_DOMAIN
app.jinja_env.globals["firebase_project_id"] = Config.FIREBASE_PROJECT_ID
app.jinja_env.globals["firebase_storage_bucket"] = Config.FIREBASE_STORAGE_BUCKET
app.jinja_env.globals["firebase_messaging_sender_id"] = Config.FIREBASE_MESSAGING_SENDER_ID
app.jinja_env.globals["firebase_app_id"] = Config.FIREBASE_APP_ID
app.jinja_env.globals["has_voice_assistant"] = Config.has_voice_assistant


@app.before_request
def enforce_onboarding_gate():
    if request.endpoint in ONBOARDING_EXEMPT_ROUTES or request.endpoint is None:
        return None
    if not session.get("authenticated"):
        return redirect(url_for("auth"))
    if not session.get("location") and request.endpoint != "index":
        return redirect(url_for("index"))
    return None


def _order_steps(status):
    if status == "Cancelled":
        return [{"label": label, "done": False, "time": None} for label in STATUS_SEQUENCE], 0
    if status in STATUS_SEQUENCE:
        current_index = STATUS_SEQUENCE.index(status)
    else:
        current_index = 0
    steps = [
        {"label": label, "done": i <= current_index, "time": None}
        for i, label in enumerate(STATUS_SEQUENCE)
    ]
    progress_percent = round((current_index + 0.5) / len(STATUS_SEQUENCE) * 100)
    return steps, progress_percent


@app.context_processor
def inject_globals():
    user = current_user()
    return {
        "cart_count": sum(i.qty for i in user.cart_items) if user else 0,
        "categories": [c.to_dict() for c in Category.query.order_by(Category.display_order).all()],
    }


def _looks_like_email(raw):
    return bool(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", raw or ""))


def _start_email_otp(email):
    OtpCode.query.filter_by(
        contact_type="email", contact_value=email, consumed=False
    ).update({"consumed": True})

    code = f"{random.randint(0, 999999):06d}"
    otp = OtpCode(
        contact_type="email",
        contact_value=email,
        code=code,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=Config.OTP_TTL_MINUTES),
    )
    db.session.add(otp)
    db.session.commit()

    try:
        send_otp_email(email, code)
    except NotificationError:
        otp.consumed = True
        db.session.commit()
        raise


def _find_or_create_user_by_google(info):
    google_sub = info.get("sub")
    email = info.get("email", "")
    user = User.query.filter_by(google_sub=google_sub).first()
    if user is None and email:
        user = User.query.filter_by(email=email).first()
        if user is not None:
            user.google_sub = google_sub
    if user is None:
        user = User(
            google_sub=google_sub,
            email=email or None,
            name=info.get("name", "Machassan Guest"),
        )
        db.session.add(user)
    db.session.commit()
    return user


def _find_or_create_user_by_contact(contact_type, contact_value, profile=None):
    filters = {"phone": contact_value} if contact_type == "phone" else {"email": contact_value}
    user = User.query.filter_by(**filters).first()
    if user is None:
        user = User(**filters)
        if profile and profile.get("name"):
            user.name = profile["name"]
        if profile and profile.get("address"):
            user.address = profile["address"]
        db.session.add(user)
        db.session.commit()
    elif profile:
        if profile.get("name") and user.name == "Machassan Guest":
            user.name = profile["name"]
        if profile.get("address") and not user.address:
            user.address = profile["address"]
        db.session.commit()
    return user


@app.route("/location", methods=["GET", "POST"])
def location_picker():
    if not session.get("authenticated"):
        return redirect(url_for("auth"))

    if request.method == "POST":
        address = request.form.get("address", "").strip()
        lat = request.form.get("lat", "").strip()
        lng = request.form.get("lng", "").strip()
        if not address or not lat or not lng:
            flash("Please select a location on the map or search for an address first.")
            return redirect(url_for("index"))
        session["location"] = {"address": address, "lat": lat, "lng": lng}
        return redirect(url_for("index"))

    return redirect(url_for("index"))


@app.route("/auth", methods=["GET", "POST"])
def auth():
    if session.get("authenticated"):
        return redirect(url_for("index"))

    if request.method == "POST":
        method = request.form.get("method")
        name = request.form.get("name", "").strip()
        address = request.form.get("address", "").strip()

        if method != "email":
            return render_template("auth.html", error="Choose a sign-in method.")

        if not name or not address:
            return render_template("auth.html", error="Please enter your name and delivery address.")

        email = request.form.get("email", "").strip()
        if not _looks_like_email(email):
            return render_template("auth.html", error="Enter a valid email address.")
        session["pending_contact"] = {"type": "email", "value": email}
        session["pending_profile"] = {"name": name, "address": address}
        try:
            _start_email_otp(email)
        except NotificationError:
            return render_template(
                "auth.html",
                error="We couldn't send a verification code right now. Please try again later.",
            )
        return redirect(url_for("otp_verify"))

    return render_template("auth.html", error=None)


@app.route("/auth/firebase-phone", methods=["POST"])
def auth_firebase_phone():
    id_token_str = request.form.get("id_token", "")
    name = request.form.get("name", "").strip()
    address = request.form.get("address", "").strip()

    try:
        decoded = firebase_auth.verify_id_token(id_token_str)
    except Exception:
        return render_template("auth.html", error="Phone verification failed. Please try again.")

    phone = decoded.get("phone_number")
    if not phone:
        return render_template("auth.html", error="Phone verification failed. Please try again.")

    profile = {"name": name, "address": address}
    user = _find_or_create_user_by_contact("phone", phone, profile)
    session["authenticated"] = True
    session["user_id"] = user.id
    return redirect(url_for("index"))


@app.route("/auth/google", methods=["POST"])
def auth_google():
    credential = request.form.get("credential", "")
    try:
        info = id_token.verify_oauth2_token(
            credential, google_requests.Request(), Config.GOOGLE_OAUTH_CLIENT_ID
        )
    except ValueError:
        return render_template("auth.html", error="Google sign-in failed. Please try again.")

    user = _find_or_create_user_by_google(info)
    session["authenticated"] = True
    session["user_id"] = user.id
    return redirect(url_for("index"))


@app.route("/otp", methods=["GET", "POST"])
def otp_verify():
    if not session.get("pending_contact"):
        return redirect(url_for("auth"))

    contact = session["pending_contact"]

    if request.method == "POST":
        entered = "".join(request.form.getlist("digit"))
        otp = OtpCode.is_valid(contact["type"], contact["value"], entered)
        if otp is not None:
            otp.consumed = True
            profile = session.get("pending_profile")
            user = _find_or_create_user_by_contact(contact["type"], contact["value"], profile)
            session["authenticated"] = True
            session["user_id"] = user.id
            db.session.commit()
            session.pop("pending_contact", None)
            session.pop("pending_profile", None)
            return redirect(url_for("index"))
        return render_template("otp.html", contact=contact, error="Incorrect code. Please try again.")

    return render_template("otp.html", contact=contact, error=None)


@app.route("/otp/resend", methods=["POST"])
def otp_resend():
    contact = session.get("pending_contact")
    if not contact:
        return redirect(url_for("auth"))
    try:
        _start_email_otp(contact["value"])
    except NotificationError:
        return render_template(
            "otp.html",
            contact=contact,
            error="We couldn't resend a verification code right now. Please try again later.",
        )
    return redirect(url_for("otp_verify"))


@app.route("/")
def index():
    deals = [d.to_dict() for d in Deal.query.all()]
    products = [p.to_dict() for p in Product.query.order_by(Product.id).limit(8).all()]
    return render_template("index.html", deals=deals, products=products)


@app.route("/menu")
def menu():
    products = [p.to_dict() for p in Product.query.order_by(Product.id).all()]
    return render_template("menu.html", products=products)


@app.route("/product/<product_id>")
def product_detail(product_id):
    product = Product.query.filter_by(slug=product_id).first()
    if product is None:
        abort(404)
    related = (
        Product.query.filter(Product.category_slug == product.category_slug, Product.slug != product_id)
        .limit(4)
        .all()
    )
    back_url = request.args.get("back") or safe_back_url(request.referrer)
    return render_template(
        "product.html",
        product=product.to_dict(),
        related=[p.to_dict() for p in related],
        back_url=back_url,
    )


@app.route("/cart")
def cart():
    user = current_user()
    cart_items = [i.to_dict() for i in user.cart_items]
    summary = compute_summary(cart_items)
    return render_template("cart.html", cart_items=cart_items, summary=summary)


@app.route("/cart/add/<product_id>", methods=["POST"])
def cart_add(product_id):
    user = current_user()
    product = Product.query.filter_by(slug=product_id).first()
    if product is None:
        abort(404)

    size = request.form.get("size", "")
    extras = request.form.getlist("extras")
    try:
        qty = int(request.form.get("qty", "1"))
    except ValueError:
        qty = 1
    qty = max(1, qty)

    selected_size, selected_extras, unit_price = resolve_price(product, size, extras)

    existing = CartItem.query.filter_by(
        user_id=user.id,
        product_id=product.id,
        selected_size=selected_size,
    ).filter(CartItem.selected_extras == selected_extras).first()

    if existing is not None:
        existing.qty += qty
    else:
        db.session.add(CartItem(
            user_id=user.id,
            product_id=product.id,
            qty=qty,
            selected_size=selected_size,
            selected_extras=selected_extras,
            unit_price=unit_price,
        ))
    db.session.commit()
    flash(f"Added {product.name} to your cart.")
    back_url = safe_back_url(request.form.get("back"))
    return redirect(back_url or url_for("product_detail", product_id=product_id))


@app.route("/cart/add-deal/<deal_slug>", methods=["POST"])
def cart_add_deal(deal_slug):
    user = current_user()
    deal = Deal.query.filter_by(slug=deal_slug).first()
    if deal is None or not deal.items:
        abort(404)

    full_price = sum(float(item.product.price) * item.qty for item in deal.items)
    deal_price = float(deal.price)
    scale = (deal_price / full_price) if full_price else 1.0

    allocated = 0.0
    for index, item in enumerate(deal.items):
        if index == len(deal.items) - 1:
            line_total = round(deal_price - allocated, 2)
        else:
            line_total = round(float(item.product.price) * item.qty * scale, 2)
            allocated += line_total
        unit_price = round(line_total / item.qty, 2)

        existing = CartItem.query.filter_by(
            user_id=user.id,
            product_id=item.product_id,
            selected_size=None,
        ).filter(CartItem.selected_extras == []).first()

        if existing is not None:
            existing.qty += item.qty
            existing.unit_price = unit_price
        else:
            db.session.add(CartItem(
                user_id=user.id,
                product_id=item.product_id,
                qty=item.qty,
                selected_size=None,
                selected_extras=[],
                unit_price=unit_price,
            ))

    db.session.commit()
    flash(f"Added {deal.title} to your cart.")
    return redirect(url_for("cart"))


@app.route("/cart/increase/<int:item_id>", methods=["POST"])
def cart_increase(item_id):
    user = current_user()
    item = CartItem.query.filter_by(id=item_id, user_id=user.id).first()
    if item is None:
        abort(404)
    item.qty += 1
    db.session.commit()
    return redirect(url_for("cart"))


@app.route("/cart/decrease/<int:item_id>", methods=["POST"])
def cart_decrease(item_id):
    user = current_user()
    item = CartItem.query.filter_by(id=item_id, user_id=user.id).first()
    if item is None:
        abort(404)
    item.qty = max(1, item.qty - 1)
    db.session.commit()
    return redirect(url_for("cart"))


@app.route("/cart/remove/<int:item_id>", methods=["POST"])
def cart_remove(item_id):
    user = current_user()
    item = CartItem.query.filter_by(id=item_id, user_id=user.id).first()
    if item is None:
        abort(404)
    db.session.delete(item)
    db.session.commit()
    return redirect(url_for("cart"))


@app.route("/checkout")
def checkout():
    user = current_user()
    cart_items = [i.to_dict() for i in user.cart_items]
    summary = compute_summary(cart_items)
    return render_template(
        "checkout.html", cart_items=cart_items, summary=summary, user=user.to_display_dict()
    )


@app.route("/place-order", methods=["POST"])
def place_order():
    user = current_user()
    if not user.cart_items:
        return redirect(url_for("cart"))

    name = request.form.get("name", "").strip()
    address = request.form.get("address", "").strip()
    phone = request.form.get("phone", "").strip()
    email = request.form.get("email", "").strip()
    payment = request.form.get("payment", "").strip()

    def _checkout_error(message):
        cart_items = [i.to_dict() for i in user.cart_items]
        summary = compute_summary(cart_items)
        return render_template(
            "checkout.html",
            cart_items=cart_items,
            summary=summary,
            user=user.to_display_dict(),
            error=message,
        )

    if not name or not address or not phone or not email or not payment:
        return _checkout_error("Please fill in all delivery details and select a payment method.")

    if not _looks_like_email(email):
        return _checkout_error("Enter a valid email address.")

    if email != user.email:
        existing = User.query.filter_by(email=email).first()
        if existing is not None and existing.id != user.id:
            return _checkout_error("That email address is already linked to another account.")
        user.email = email

    cart_items = [i.to_dict() for i in user.cart_items]
    summary = compute_summary(cart_items)

    order = Order(
        user_id=user.id,
        delivery_name=name,
        delivery_address=address,
        delivery_phone=phone,
        payment_method=payment,
        subtotal=summary["subtotal"],
        delivery_fee=summary["delivery_fee"],
        tax=summary["tax"],
        total=summary["total"],
    )
    db.session.add(order)
    db.session.flush()
    order.order_number = f"ORD-{1000 + order.id}"

    for item in user.cart_items:
        db.session.add(OrderItem(
            order_id=order.id,
            product_id=item.product_id,
            product_name=item.product.name,
            product_image=item.product.image,
            unit_price=item.unit_price,
            qty=item.qty,
            selected_size=item.selected_size,
            selected_extras=item.selected_extras,
            notes=item.notes,
        ))
        db.session.delete(item)

    db.session.commit()

    if user.email:
        try:
            send_order_confirmation_email(user.email, order)
        except NotificationError as exc:
            app.logger.warning("Order confirmation email failed for order %s: %s", order.order_number, exc)
    if user.phone:
        try:
            send_order_confirmation_sms(user.phone, order)
        except NotificationError as exc:
            app.logger.warning("Order confirmation SMS failed for order %s: %s", order.order_number, exc)

    return redirect(url_for("tracking", order_id=order.order_number))


@app.route("/tracking/<order_id>")
def tracking(order_id):
    user = current_user()
    order = Order.query.filter_by(order_number=order_id, user_id=user.id).first()
    if order is None:
        abort(404)
    steps, progress_percent = _order_steps(order.status)
    order_items = [i.to_display_dict() for i in order.items]
    return render_template(
        "tracking.html",
        order=order.to_display_dict(),
        steps=steps,
        progress_percent=progress_percent,
        cart_items=order_items,
        summary=order.to_display_dict(),
    )


@app.route("/profile")
def profile():
    user = current_user()
    orders = Order.query.filter_by(user_id=user.id).order_by(Order.created_at.desc()).all()
    return render_template(
        "profile.html", user=user.to_display_dict(), order_history=[o.to_dict() for o in orders]
    )


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("auth"))


@app.cli.command("seed-db")
def seed_db_command():
    from seed import seed_db
    seed_db()
    print("Database seeded.")


if __name__ == "__main__":
    app.run(debug=True)
