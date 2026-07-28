import json

import ollama
from flask import Blueprint, jsonify, request, session, url_for

from config import Config
from extensions import db, limiter
from helpers import compute_summary, current_user, resolve_price
from models import CartItem, Product

voice_bp = Blueprint("voice", __name__)

_client = ollama.Client(host=Config.OLLAMA_HOST) if Config.has_voice_assistant else None

MAX_TOOL_ROUNDS = 6

SYSTEM_PROMPT = """You are a fast-food ordering assistant. Be warm, brief, natural.

Rules:
1. Never say an item was added or removed unless you used a function call to
   do it in this turn. If you have not used a function call yet, do not claim
   the action happened.
2. If the item or size is unclear, ask one short question instead of
   guessing. Do not use a function call yet.
3. If the request is clear, use a function call right away instead of talking
   about it first.
4. Only mention items from the menu below, using their exact id. Never invent
   an item, size, or price.
5. To remove something already in the cart, find its line id in the current
   cart below and use that id.
6. To change a quantity (e.g. "make it two"), add the same item again with a
   function call — quantities for the same item combine automatically.
7. Keep spoken replies to one short sentence — they are read aloud.

Menu (id, name, category, price, sizes, extras):
{catalog_json}

Current cart (line id, item, qty):
{cart_json}
"""

TOOL_SPECS = [
    {
        "name": "addToCart",
        "description": (
            "Add a specific quantity of a real product (by exact id from the menu) to the "
            "customer's cart, with an optional size and extras. If the product has size "
            "options and the customer didn't specify one, ask a clarifying question instead "
            "of calling this — do not guess a size silently. Adding the same item again "
            "increases its quantity, so this also handles requests like 'make it two'."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "product_slug": {"type": "string", "description": "Exact menu item id, e.g. 'p5'"},
                "qty": {"type": "integer", "minimum": 1, "default": 1},
                "size": {
                    "type": "string",
                    "description": "Must exactly match one of the product's listed sizes",
                },
                "extras": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Each must exactly match one of the product's listed extras",
                },
                "notes": {
                    "type": "string",
                    "maxLength": 280,
                    "description": "Free-text special instructions, e.g. 'no onions', 'extra spicy'",
                },
            },
            "required": ["product_slug", "qty"],
        },
    },
    {
        "name": "removeFromCart",
        "description": "Remove a line item entirely from the cart, e.g. 'remove the coke'. Use the cart_item_id from the current cart listed above.",
        "parameters": {
            "type": "object",
            "properties": {"cart_item_id": {"type": "integer"}},
            "required": ["cart_item_id"],
        },
    },
    {
        "name": "navigateTo",
        "description": "Take the customer to a different page of the site, e.g. 'open the menu', 'show my cart', 'go home'.",
        "parameters": {
            "type": "object",
            "properties": {
                "page": {
                    "type": "string",
                    "enum": ["menu", "cart", "home", "checkout", "profile"],
                    "description": "Which page to open",
                },
            },
            "required": ["page"],
        },
    },
]

NAVIGATE_ENDPOINTS = {
    "menu": "menu",
    "cart": "cart",
    "home": "index",
    "checkout": "checkout",
    "profile": "profile",
}

TOOLS = [{"type": "function", "function": spec} for spec in TOOL_SPECS]

CHECKOUT_KEYWORDS = ("checkout", "check out", "that's all", "thats all", "i'm done", "im done", "place my order", "place the order")


def _catalog_json():
    products = Product.query.order_by(Product.id).all()
    lean = []
    for p in products:
        entry = {"id": p.slug, "name": p.name, "category": p.category_slug, "price": float(p.price)}
        options = p.options or {}
        if options.get("sizes"):
            entry["sizes"] = [s["label"] for s in options["sizes"]]
        if options.get("extras"):
            entry["extras"] = [e["label"] for e in options["extras"]]
        lean.append(entry)
    return json.dumps(lean, separators=(",", ":"))


def _serialize_cart(user):
    cart_items = [i.to_dict() for i in user.cart_items]
    summary = compute_summary(cart_items)
    return cart_items, summary


def _cart_json(user):
    cart_items, _ = _serialize_cart(user)
    if not cart_items:
        return "(empty)"
    lean = [{"cart_item_id": i["id"], "item": i["name"], "qty": i["qty"]} for i in cart_items]
    return json.dumps(lean, separators=(",", ":"))


def _add_to_cart(user, product_slug, qty, size=None, extras=None, notes=None):
    product = Product.query.filter_by(slug=product_slug).first()
    if product is None:
        return json.dumps({"error": "product_not_found", "slug": product_slug}), None

    qty = max(1, int(qty))
    selected_size, selected_extras, unit_price = resolve_price(product, size, extras)

    existing = CartItem.query.filter_by(
        user_id=user.id,
        product_id=product.id,
        selected_size=selected_size,
    ).filter(CartItem.selected_extras == (selected_extras or [])).first()

    if existing is not None:
        existing.qty += qty
        if notes:
            existing.notes = notes
        item = existing
    else:
        item = CartItem(
            user_id=user.id,
            product_id=product.id,
            qty=qty,
            selected_size=selected_size,
            selected_extras=selected_extras,
            unit_price=unit_price,
            notes=notes,
        )
        db.session.add(item)
    db.session.commit()

    label = product.name + (f" ({selected_size})" if selected_size else "")
    event = {"type": "toast", "message": f"Added {label} x{qty}"}
    result = json.dumps({"ok": True, "cart_item_id": item.id, "added": label, "qty": qty})
    return result, event


def _remove_from_cart(user, cart_item_id):
    item = CartItem.query.filter_by(id=cart_item_id, user_id=user.id).first()
    if item is None:
        return json.dumps({"error": "cart_item_not_found", "cart_item_id": cart_item_id}), None

    name = item.product.name
    db.session.delete(item)
    db.session.commit()

    event = {"type": "toast", "message": f"Removed {name}"}
    result = json.dumps({"ok": True, "removed": name})
    return result, event


def _go_to_checkout(user):
    if not user.cart_items:
        return json.dumps({"error": "cart_empty"}), None
    return json.dumps({"ok": True}), {"type": "navigate", "url": url_for("checkout")}


def _navigate_to(page):
    endpoint = NAVIGATE_ENDPOINTS.get(page)
    if endpoint is None:
        return json.dumps({"error": "unknown_page", "page": page}), None
    return json.dumps({"ok": True}), {"type": "navigate", "url": url_for(endpoint)}


def _execute_tool(name, tool_input, user):
    if name == "addToCart":
        return _add_to_cart(
            user,
            tool_input.get("product_slug"),
            tool_input.get("qty", 1),
            tool_input.get("size"),
            tool_input.get("extras"),
            tool_input.get("notes"),
        )
    if name == "removeFromCart":
        return _remove_from_cart(user, tool_input.get("cart_item_id"))
    if name == "navigateTo":
        return _navigate_to(tool_input.get("page"))
    return json.dumps({"error": "unknown_tool", "name": name}), None


@voice_bp.route("/turn", methods=["POST"])
@limiter.limit("20/minute")
def turn():
    if not Config.has_voice_assistant:
        return jsonify({"error": "voice_assistant_unavailable"}), 503

    user = current_user()
    if user is None:
        return jsonify({"error": "unauthenticated"}), 401

    transcript = (request.get_json(silent=True) or {}).get("transcript", "").strip()
    if not transcript:
        return jsonify({"error": "empty_transcript"}), 400

    lowered = transcript.lower()
    if any(kw in lowered for kw in CHECKOUT_KEYWORDS):
        result, event = _go_to_checkout(user)
        if event is not None:
            cart_items, summary = _serialize_cart(user)
            return jsonify({
                "reply_text": "Perfect. Taking you to checkout now.",
                "cart": {"items": cart_items, "summary": summary},
                "cart_count": sum(i["qty"] for i in cart_items),
                "ui_events": [],
                "action": event,
            })
        # Empty cart — fall through to the LLM so it can explain naturally.

    history = session.get("assistant_history", [])
    history.append({"role": "user", "content": transcript})

    system_message = {
        "role": "system",
        "content": SYSTEM_PROMPT.format(catalog_json=_catalog_json(), cart_json=_cart_json(user)),
    }

    ui_events = []
    action = None
    reply_text = ""

    try:
        for _ in range(MAX_TOOL_ROUNDS):
            response = _client.chat(
                model=Config.OLLAMA_MODEL,
                messages=[system_message] + history,
                tools=TOOLS,
                options={"temperature": Config.OLLAMA_TEMPERATURE},
            )
            message = response.message
            assistant_entry = {"role": "assistant", "content": message.content or ""}
            if message.tool_calls:
                assistant_entry["tool_calls"] = [
                    {"function": {"name": c.function.name, "arguments": dict(c.function.arguments)}}
                    for c in message.tool_calls
                ]
            history.append(assistant_entry)

            if not message.tool_calls:
                reply_text = message.content or "I didn't quite catch that. Could you say it again?"
                break

            for call in message.tool_calls:
                name = call.function.name
                tool_input = call.function.arguments or {}
                try:
                    result, event = _execute_tool(name, tool_input, user)
                except Exception as exc:
                    result, event = json.dumps({"error": str(exc)}), None
                if event and event.get("type") == "navigate":
                    action = event
                elif event:
                    ui_events.append(event)
                history.append({"role": "tool", "content": result})
    except ollama.ResponseError as exc:
        if exc.status_code == 404:
            return jsonify({"error": "assistant_model_not_found"}), 503
        return jsonify({"error": "assistant_unavailable"}), 503
    except ConnectionError:
        return jsonify({"error": "assistant_unavailable"}), 503

    session["assistant_history"] = history[-40:]

    cart_items, summary = _serialize_cart(user)
    return jsonify({
        "reply_text": reply_text,
        "cart": {"items": cart_items, "summary": summary},
        "cart_count": sum(i["qty"] for i in cart_items),
        "ui_events": ui_events,
        "action": action,
    })


@voice_bp.route("/reset", methods=["POST"])
def reset():
    session.pop("assistant_history", None)
    return jsonify({"ok": True})


@voice_bp.route("/state", methods=["GET"])
def state():
    if not Config.has_voice_assistant:
        return jsonify({"error": "voice_assistant_unavailable"}), 503
    user = current_user()
    if user is None:
        return jsonify({"error": "unauthenticated"}), 401
    cart_items, summary = _serialize_cart(user)
    return jsonify({
        "cart": {"items": cart_items, "summary": summary},
        "cart_count": sum(i["qty"] for i in cart_items),
    })
