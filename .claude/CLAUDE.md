# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Machassan is a McDonald's-inspired fast-food ordering site, built as a Flask app with Jinja2 templates and Tailwind CSS (loaded via CDN, no build step). It is backed by a real **Postgres database** via Flask-SQLAlchemy + Flask-Migrate (Alembic) — products, deals, users, cart items, orders, and OTP codes are all persisted rows, not in-memory mock data. Cart mutations, checkout, and order placement are real writes (`db.session.add/commit`), and survive reloads/restarts.

The app also has real (non-mocked) integrations: Google Sign-In, Firebase phone-number auth, Twilio SMS + SMTP email for OTP/order-confirmation delivery, and a Gemini-powered voice ordering assistant (speech-to-text in the browser, tool-calling against the cart on the backend).

## Running the app

```bash
pip install -r requirements.txt
flask --app app db upgrade     # apply Alembic migrations (migrations/versions/)
flask --app app seed-db        # populate categories/products/deals from seed.py
python app.py                  # or: flask --app app run --debug
```

Runs on `http://127.0.0.1:5000` with the reloader/debugger enabled (`app.run(debug=True)`).

There is no test suite or linter configured in this repo — don't invent commands for these. There is a migration/build step: any change to `models.py` needs a new Alembic revision (`flask --app app db migrate -m "..."` then review the generated file in `migrations/versions/` before `db upgrade`).

### Required environment

Copy values into a `.env` file at the repo root (already gitignored) — `config.py` calls `load_dotenv()` on import:

```
FLASK_SECRET_KEY=...          # session signing key
DATABASE_URL=...              # postgresql+psycopg://user:pass@host:port/db — REQUIRED, no default, app fails to start without it
GOOGLE_MAPS_API_KEY=...       # Maps JavaScript API + Places API, used on /location
GOOGLE_OAUTH_CLIENT_ID=...    # OAuth 2.0 Client ID, used for Google Sign-In on /auth

FIREBASE_SERVICE_ACCOUNT_PATH=firebase-service-account.json   # backend token verification for phone auth
FIREBASE_API_KEY=... / FIREBASE_AUTH_DOMAIN=... / FIREBASE_PROJECT_ID=... / FIREBASE_STORAGE_BUCKET=... / FIREBASE_MESSAGING_SENDER_ID=... / FIREBASE_APP_ID=...

TWILIO_ACCOUNT_SID=... / TWILIO_AUTH_TOKEN=... / TWILIO_FROM_NUMBER=...   # SMS OTP + order confirmation
SMTP_HOST=... / SMTP_PORT=... / SMTP_USERNAME=... / SMTP_PASSWORD=... / SMTP_FROM_EMAIL=...  # email OTP + order confirmation

OTP_TTL_MINUTES=10
DELIVERY_FEE=2.99
TAX_RATE=0.08

GEMINI_API_KEY=...             # enables the voice assistant if set
GEMINI_MODEL=gemini-flash-lite-latest
GEMINI_TEMPERATURE=0.2
VOICE_ASSISTANT_ENABLED=true
```

All feature flags in `config.py` (`has_sms`, `has_email`, `has_firebase_phone_auth`, `has_voice_assistant`) degrade gracefully when their env vars are missing — the UI hides/disables the corresponding feature rather than crashing. `DATABASE_URL` is the one exception: `Config.SQLALCHEMY_DATABASE_URI = os.environ["DATABASE_URL"]` (no `.get()` default), so the app raises `KeyError` at import time without it.

Phone auth needs **two** things to actually work end-to-end, not just one: the `FIREBASE_*` env vars render the frontend widget, but the backend only calls `firebase_auth.verify_id_token(...)` (in `auth_firebase_phone()`) if `firebase_admin.initialize_app(...)` ran, which additionally requires the JSON key file at `FIREBASE_SERVICE_ACCOUNT_PATH` to exist on disk (gitignored, not in the repo by default).

All these keys/flags are exposed to templates only via `app.jinja_env.globals` (`google_maps_api_key`, `google_oauth_client_id`, `has_firebase_phone_auth`, `firebase_*`, `has_voice_assistant`) — never hardcode them elsewhere.

## Architecture

### Module layout

- `app.py` — routes only. Imports models/helpers/config; no data definitions live here anymore.
- `models.py` — SQLAlchemy models: `Category`, `Product`, `Deal`, `User`, `OtpCode`, `CartItem`, `Order`, `OrderItem`. Each has a `to_dict()`/`to_display_dict()` that mirrors the shape templates expect (this is where `DEAL_COLOR_CLASSES`/`STATUS_CLASSES`/`STATUS_SEQUENCE` live now, not in `app.py`).
- `extensions.py` — the shared `db` (SQLAlchemy), `migrate` (Flask-Migrate), `limiter` (Flask-Limiter) instances, initialized in `app.py`.
- `config.py` — reads all env vars once into a `Config` class; computes the `has_*` feature flags.
- `helpers.py` — `current_user()` (loads `User` from `session["user_id"]`), `compute_summary()` (cart totals), `resolve_price()` (size/extras pricing — shared by the manual cart-add route and the voice assistant so both charge identically).
- `notifications.py` — real Twilio SMS + SMTP email senders for OTP codes and order confirmations (HTML + plain-text emails). Raises `NotificationError` when unconfigured or on send failure; callers in `app.py` catch it and show a user-facing error rather than crashing.
- `voice_assistant.py` — a Flask blueprint (`voice_bp`, mounted at `/api/assistant`) wrapping Gemini function-calling (`searchProducts`, `addToCart`, `removeFromCart`, `navigateTo`) against the same `CartItem`/`Product` models the rest of the app uses. Conversation history is kept server-side in an in-process dict keyed by user id (not the session cookie — Gemini's `thought_signature` payloads are too large for a cookie); this is single-process only and would need Redis/a DB table behind multiple workers.
- `seed.py` — idempotent upsert-based seeding (`flask --app app seed-db`) for categories/products/deals; source of truth for what "the menu" contains in dev.
- `migrations/` — Alembic, wired through Flask-Migrate (`migrations/env.py` pulls the engine from `current_app.extensions['migrate']`). Revisions so far: initial schema, JSONB for options/selected_extras, notes columns on cart/order items.

### Onboarding gate precedes the whole app

`app.py`'s `enforce_onboarding_gate()` (`@app.before_request`) checks **auth before location**: if `session["authenticated"]` is falsy it redirects to `/auth`. Once authenticated, if `session["location"]` is missing it lets the request through **only** for the `index` endpoint — every other gated route redirects to `index` (`/`) instead. This is because location capture is no longer a standalone page: `index.html` renders a location-picker **modal** (`templates/partials/location_modal.html`) directly on top of the homepage whenever `session.get("location")` is falsy, so "redirect to location" and "redirect to home" are the same thing now. Routes exempt from the gate entirely are listed by **endpoint name** (Flask function name, not URL path) in `ONBOARDING_EXEMPT_ROUTES`: `location_picker`, `auth`, `auth_google`, `auth_firebase_phone`, `otp_verify`, `otp_resend`, `static`. When adding a new route that should be reachable pre-onboarding, add its function name to that set.

Actual flow: hit any gated route → `/auth` (email, Google Sign-In, or Firebase phone) → `/otp` (email/phone only — 6-digit code; Google and phone-via-Firebase skip straight to `authenticated=True`) → lands on `/` (`index`), which shows the location modal on top of the homepage until the user confirms a location (POSTing to `/location`, still handled by the `location_picker` view — it just no longer renders its own page, only redirects back to `index` with `session["location"]` set). The app does **not** currently redirect back to whichever page originally triggered the gate before landing on `/`.

OTP codes are persisted in the `otp_code` table (`OtpCode.is_valid()` checks contact/code/expiry/consumed) and delivered for real via `notifications.send_otp_email`/`send_otp_sms` — there is no `print()`/`demo_otp` fallback; if Twilio/SMTP aren't configured (`has_sms`/`has_email` false), sending raises `NotificationError` and the user sees an inline error instead of a code.

`auth.html` and `otp.html` are **standalone HTML documents**, not `{% extends "base.html" %}` — they don't get the site navbar/footer, and each repeats its own `<head>` (Tailwind CDN + config + Google Fonts). Keep them in sync manually if the Tailwind theme config in `base.html` changes. `auth.html` additionally loads the Firebase JS SDK and a reCAPTCHA container when `has_firebase_phone_auth` is true. There is no standalone `location.html` anymore — its map/search/confirm UI lives in `templates/partials/location_modal.html`, a normal macro imported and conditionally rendered by `index.html`, so it gets the site's Tailwind config from `base.html` for free instead of repeating it.

### Everything else is DB-backed Jinja rendering

Routes query `models.py` directly and pass `.to_dict()`/`.to_display_dict()` results to `render_template` — e.g. `Product.query.order_by(Product.id).all()`, `db.session.add(CartItem(...))`. There is no in-memory mock data left in `app.py`.

`templates/base.html` is the real site shell (navbar, footer, floating mobile cart button, page-load overlay, voice-assistant FAB when enabled, Tailwind config with the `machassan-red` / `machassan-yellow` / `machassan-dark` / `machassan-light` custom colors). All non-onboarding pages (`index.html`, `menu.html`, `product.html`, `cart.html`, `checkout.html`, `tracking.html`, `profile.html`) extend it.

Reusable pieces live in `templates/partials/` as **Jinja macros** (`{% macro render(...) %}` in `product_card.html`, `category_card.html`, `deal_card.html`, `order_summary.html`), imported per-template with `{% import "partials/x.html" as x %}` — not plain `{% include %}`, because they take parameters. `_macros.html` holds the shared `button()`/`text_input()`/`textarea_input()` macros used for the design system's buttons and form fields; import it wherever those are needed rather than hand-writing Tailwind class strings again.

### Images

Product/deal images are **hotlinked Unsplash URLs** stored in the `Product.image`/`Deal.image` columns (seeded via `seed.py`, not literals in `app.py`) — the app needs internet access for images to load. `static/img/placeholders/` contains an older set of local SVG gradient+emoji placeholders that are no longer referenced anywhere but kept on disk as an offline fallback. All image references in templates go through the `image_url()` Jinja global (registered in `app.py`), which passes through `http(s)://` URLs unchanged and otherwise resolves local paths via `url_for('static', ...)` — always use `image_url(x.image)`, not `url_for('static', filename=...)` directly.

### Client-side JS is vanilla, scoped per page

- `static/js/main.js` — mobile nav hamburger toggle; loaded on every page via `base.html`.
- `static/js/page-loader.js` — full-page loading overlay + submit-button spinner shown on any same-origin link click or form submit; loaded on every page. Because cart/order mutations are now real server round-trips (full page reloads), this is what gives the UI its perceived responsiveness.
- `static/js/menu-filter.js` — category tab filtering on `/menu`, toggles `hidden` on product cards via `data-category`/`data-category-tab` attributes. Purely client-side, no server round-trip.
- `static/js/qty-widget.js` — the +/- quantity stepper on `/product/<id>` (`data-qty-widget`/`data-qty`/`data-qty-input`); only adjusts a hidden form field before submit — the actual add-to-cart is a real POST to `/cart/add/<id>`. Cart increment/decrement/remove on `/cart` are plain POST forms (`/cart/increase`, `/cart/decrease`, `/cart/remove`) with no client-side JS at all — every click round-trips and re-renders from the DB.
- `static/js/voice-assistant.js` — mic button + Web Speech API (`SpeechRecognition`) for the voice ordering assistant; hides its own FAB if the browser has no speech recognition support. Talks to `/api/assistant/turn|reset|state` (`voice_assistant.py`), rate-limited via `limiter` (20/minute on `/turn`).

Page-specific scripts are pushed via `{% block scripts %}` in `base.html`, not loaded globally (except the four listed above as always-on).

### Known UI/Tailwind gotcha already fixed once

When building radio/checkbox "pill" selectors styled with Tailwind's `peer` + `peer-checked:`, each `input.peer` + its `label` must be wrapped in its own container. If multiple `.peer` siblings share one parent (e.g. a `flex` row of size options), `peer-checked:` on a later label matches based on *any* preceding checked peer, not just its own paired input — see the size-selector fix in `templates/product.html` for the pattern to follow when adding similar controls.
