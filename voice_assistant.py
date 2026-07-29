import json
import re

from flask import Blueprint, jsonify, request, url_for
from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from config import Config
from extensions import db, limiter
from helpers import compute_summary, current_user, resolve_price
from models import CartItem, Product

voice_bp = Blueprint("voice", __name__)

_client = genai.Client(api_key=Config.GEMINI_API_KEY) if Config.has_voice_assistant else None

MAX_TOOL_ROUNDS = 6
MAX_HISTORY_TURNS = 40

# Conversation history is kept server-side, keyed by user id, rather than in the
# Flask session cookie — Gemini's thought_signature data on function-call turns
# is large enough to blow past the ~4KB browser cookie limit within a few turns.
# This is process-local (fine for this app's single-dev-server scale); it would
# need a shared store (Redis, DB table) behind multiple workers/instances.
_conversation_store = {}

# Draft delivery details the customer has stated by voice but not yet submitted
# through the real /checkout form. Seeded from the user's saved profile, kept
# server-side alongside the conversation (same process-local caveat as above).
_checkout_draft_store = {}

PAYMENT_LABELS = {"cod": "Cash on Delivery", "card": "Credit / Debit Card", "wallet": "Wallet"}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _get_checkout_draft(user):
    draft = _checkout_draft_store.get(user.id)
    if draft is None:
        draft = {
            "name": user.name or "",
            "address": user.address or "",
            "phone": user.phone or "",
            "email": user.email or "",
            "payment_method": "cod",
        }
        _checkout_draft_store[user.id] = draft
    return draft

SYSTEM_PROMPT = """You are Machassan's voice ordering assistant for a fast-food app.
You sound like a friendly restaurant cashier, not a chatbot — warm, brief, natural.

- Only reference products that appear in the catalog below, by their exact id.
  Never invent a menu item, size, price, or extra.
- Never say an item was added, changed, or removed unless you actually called
  the matching function in this turn or a previous one.
- If a request is ambiguous (which item, size, or quantity), ask a short
  clarifying question instead of guessing.
- To change a quantity (e.g. "make it two"), add the same item again — the
  same product/size/extras combination automatically combines quantities.
- To remove or otherwise refer to something already in the cart, use the
  cart_item_id from the current cart listed below.
- If the customer wants to set or change their delivery name, address, phone
  number, or email (e.g. "my phone number is...", "deliver to..."), call
  setCheckoutField — do not just say you did it.
- If the customer asks to place/confirm the order (e.g. "place my order",
  "that's everything, checkout"), call placeOrder. If required delivery
  details or a payment method are still missing, placeOrder will tell you
  what's missing — ask the customer for exactly that, then call it again.
  Never claim the order was placed unless placeOrder actually succeeded.
- Keep spoken replies short (1-2 sentences) — they are read aloud via
  text-to-speech.

Menu:
{catalog_json}

Current cart:
{cart_json}

Current delivery details on file:
{checkout_json}
"""

TOOL_SPECS = [
    {
        "name": "searchProducts",
        "description": (
            "Search the menu catalog by name, category, or description keywords. Use this "
            "if you're unsure which catalog item matches what the customer said. Never "
            "invent a product that isn't in the catalog — if nothing matches, say so."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Free-text search, e.g. 'chicken burger' or 'iced tea'"},
                "category": {
                    "type": "string",
                    "enum": ["burgers", "meals", "drinks", "desserts"],
                    "description": "Optional category filter",
                },
            },
            "required": ["query"],
        },
    },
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
                "qty": {"type": "integer", "minimum": 1},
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
    {
        "name": "setCheckoutField",
        "description": (
            "Set one delivery/checkout field the customer stated out loud — their delivery "
            "name, address, phone number, or email. Say the value back to confirm once set. "
            "Call this once per field; call it again to correct a value."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "field": {
                    "type": "string",
                    "enum": ["name", "address", "phone", "email"],
                    "description": "Which delivery detail this is",
                },
                "value": {"type": "string", "description": "The value exactly as the customer said it"},
            },
            "required": ["field", "value"],
        },
    },
    {
        "name": "placeOrder",
        "description": (
            "Submit the order using the delivery details and payment method currently on "
            "file. Call this when the customer confirms they're ready to place the order. "
            "If anything required is missing, this returns what's missing instead of placing "
            "the order — ask for it, then call placeOrder again."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "payment_method": {
                    "type": "string",
                    "enum": ["cod", "card", "wallet"],
                    "description": (
                        "Only pass this if the customer just stated a payment method this turn "
                        "(cod = cash on delivery). Omit it to use whatever is already selected."
                    ),
                },
            },
            "required": [],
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

TOOLS = [types.Tool(function_declarations=[
    types.FunctionDeclaration(
        name=spec["name"],
        description=spec["description"],
        parameters_json_schema=spec["parameters"],
    )
    for spec in TOOL_SPECS
])]

GOTO_CHECKOUT_KEYWORDS = ("checkout", "check out", "that's all", "thats all", "i'm done", "im done")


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


def _checkout_json(user):
    draft = _get_checkout_draft(user)
    lean = {k: (v if v else "(not set)") for k, v in draft.items() if k != "payment_method"}
    lean["payment_method"] = PAYMENT_LABELS.get(draft["payment_method"], draft["payment_method"])
    return json.dumps(lean, separators=(",", ":"))


def _search_products(query, category=None):
    q = Product.query
    if category:
        q = q.filter_by(category_slug=category)
    like = f"%{query}%"
    results = q.filter(db.or_(Product.name.ilike(like), Product.description.ilike(like))).all()
    lean = [{"id": p.slug, "name": p.name, "price": float(p.price)} for p in results]
    return json.dumps({"results": lean}), None


def _add_to_cart(user, product_slug, qty, size=None, extras=None, notes=None):
    product = Product.query.filter_by(slug=product_slug).first()
    if product is None:
        return json.dumps({"error": "product_not_found", "slug": product_slug}), None

    qty = max(1, int(qty or 1))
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


def _set_checkout_field(user, field, value):
    if field not in ("name", "address", "phone", "email"):
        return json.dumps({"error": "unknown_field", "field": field}), None
    value = (value or "").strip()
    if not value:
        return json.dumps({"error": "empty_value", "field": field}), None
    if field == "email" and not EMAIL_RE.match(value):
        return json.dumps({"error": "invalid_email", "field": field}), None

    draft = _get_checkout_draft(user)
    draft[field] = value

    event = {"type": "fill_field", "field": field, "value": value}
    result = json.dumps({"ok": True, "field": field, "value": value})
    return result, event


def _place_order(user, payment_method=None):
    if not user.cart_items:
        return json.dumps({"error": "cart_empty"}), None

    draft = _get_checkout_draft(user)
    if payment_method:
        if payment_method not in PAYMENT_LABELS:
            return json.dumps({"error": "unknown_payment_method", "payment_method": payment_method}), None
        draft["payment_method"] = payment_method

    missing = [f for f in ("name", "address", "phone", "email") if not draft.get(f)]
    if missing:
        return json.dumps({"error": "missing_fields", "missing": missing}), None
    if not EMAIL_RE.match(draft["email"]):
        return json.dumps({"error": "invalid_email"}), None

    event = {"type": "submit_order", "fields": dict(draft)}
    result = json.dumps({"ok": True, "submitting": True})
    return result, event


def _execute_tool(name, tool_input, user):
    if name == "searchProducts":
        return _search_products(tool_input.get("query", ""), tool_input.get("category"))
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
    if name == "setCheckoutField":
        return _set_checkout_field(user, tool_input.get("field"), tool_input.get("value"))
    if name == "placeOrder":
        return _place_order(user, tool_input.get("payment_method"))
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
    if any(kw in lowered for kw in GOTO_CHECKOUT_KEYWORDS):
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

    contents = _conversation_store.get(user.id, [])
    contents.append({"role": "user", "parts": [{"text": transcript}]})

    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT.format(
            catalog_json=_catalog_json(), cart_json=_cart_json(user), checkout_json=_checkout_json(user)
        ),
        tools=TOOLS,
        temperature=Config.GEMINI_TEMPERATURE,
    )

    ui_events = []
    action = None
    reply_text = ""

    try:
        for _ in range(MAX_TOOL_ROUNDS):
            response = _client.models.generate_content(
                model=Config.GEMINI_MODEL,
                contents=contents,
                config=config,
            )
            candidate = response.candidates[0]
            contents.append(candidate.content.model_dump(mode="json", exclude_none=True))

            parts = candidate.content.parts or []
            tool_calls = [p.function_call for p in parts if p.function_call]

            if not tool_calls:
                reply_text = response.text or "I didn't quite catch that. Could you say it again?"
                break

            function_responses = []
            for call in tool_calls:
                tool_input = dict(call.args or {})
                try:
                    result, event = _execute_tool(call.name, tool_input, user)
                except Exception as exc:
                    result, event = json.dumps({"error": str(exc)}), None
                if event and event.get("type") in ("navigate", "submit_order"):
                    action = event
                elif event:
                    ui_events.append(event)
                function_responses.append({
                    "function_response": {"name": call.name, "response": json.loads(result)},
                })
            if action is not None:
                # Terminal action (leaving the page or submitting the order) — no
                # point spending another round-trip on more talk before we go.
                reply_text = reply_text or (
                    "Placing your order now." if action["type"] == "submit_order" else "On it."
                )
                break
            contents.append({"role": "user", "parts": function_responses})
    except genai_errors.ClientError as exc:
        if getattr(exc, "code", None) == 429:
            return jsonify({"error": "assistant_rate_limited"}), 429
        return jsonify({"error": "assistant_unavailable"}), 503
    except genai_errors.ServerError:
        return jsonify({"error": "assistant_unavailable"}), 503

    _conversation_store[user.id] = contents[-MAX_HISTORY_TURNS:]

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
    user = current_user()
    if user is not None:
        _conversation_store.pop(user.id, None)
        _checkout_draft_store.pop(user.id, None)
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
