---
name: machassan-flask-backend
description: Backend development conventions for the Machassan fast-food ordering app — a Flask + Jinja2 app with a real PostgreSQL database (SQLAlchemy + Flask-Migrate), real OTP/order-confirmation delivery (Twilio SMS + SMTP email), and no mock data. Use this skill whenever adding or editing routes, models, migrations, notifications, or any backend code in the Machassan project. Trigger on requests like "add a new endpoint/route", "add a product/deal/category", "add a migration", "change the auth or OTP flow", "add an onboarding-exempt route", "change how order confirmations are sent", or any mention of app.py, models.py, Flask, SQLAlchemy, Twilio, SMTP, or the database in this repo — even if the user just says "add a feature" without naming these explicitly.
---

# Machassan Flask Backend

## What this project is

Machassan is a fast-food ordering site: a Flask app rendering Jinja2 templates styled with Tailwind
(CDN, no build step). It has a **real PostgreSQL database** (SQLAlchemy models + Flask-Migrate
migrations) and **real notification delivery** (Twilio SMS + SMTP email for OTP and order
confirmation). There is no mock/demo data or print-based OTP anymore — read `CLAUDE.md` in the repo
root first, it's the authoritative, up-to-date architecture doc and may have moved further since this
skill was written.

## File layout

```
app.py            # Flask app + routes only
config.py         # Config class — every env var lives here, plus has_sms/has_email flags
extensions.py     # shared db / migrate instances (avoids circular imports)
models.py         # Category, Product, Deal, User, OtpCode, CartItem, Order, OrderItem
notifications.py  # real Twilio SMS + SMTP email senders; raise NotificationError on failure
seed.py           # catalog seed data + seed_db(), run via `flask seed-db`
migrations/        # Flask-Migrate/Alembic history
```

Keep this modular layout. Don't collapse it back into a single file, and don't split it further into
blueprints without asking first — this module-per-concern size was a deliberate choice.

## Running & environment

```bash
pip install -r requirements.txt
cp .env.example .env               # fill in real values
flask --app app db upgrade
flask --app app seed-db
python app.py
```

No test suite or linter is configured — don't invent commands for these.

Env vars (see `.env.example`): `DATABASE_URL` (Postgres), `FLASK_SECRET_KEY`, `GOOGLE_MAPS_API_KEY` /
`GOOGLE_OAUTH_CLIENT_ID` (both optional, degrade gracefully), `TWILIO_ACCOUNT_SID` /
`TWILIO_AUTH_TOKEN` / `TWILIO_FROM_NUMBER`, `SMTP_HOST` / `SMTP_USERNAME` / `SMTP_PASSWORD` /
`SMTP_FROM_EMAIL`, `OTP_TTL_MINUTES`, `DELIVERY_FEE`, `TAX_RATE`. New secrets go in `config.py` and
get exposed to templates only via `app.jinja_env.globals` if a template genuinely needs them.

## Core architectural patterns

### 1. The onboarding gate runs before every request

`enforce_onboarding_gate()` (`@app.before_request`) forces every request through `/location` →
`/auth` unless `session["location"]` and `session["authenticated"]` are both set. Exempt routes are
listed in `ONBOARDING_EXEMPT_ROUTES` **by Flask endpoint name (the view function's name), not URL
path**. Adding a new route that must be reachable pre-onboarding (a webhook, a new auth step) without
adding its function name here is the most common bug when extending this app.

### 2. The catalog, cart, and orders are real tables — no literals in app.py

`Category` / `Product` / `Deal` are queried via SQLAlchemy (`Product.query...`) and handed to
templates via `.to_dict()`. **Keep `to_dict()` shapes stable** — templates were written against
specific keys (`id`, `name`, `category`, `price`, `image`, `badge`, `rating`, `description`,
`long_description`, `options` for products; similar for deals/categories). Adding a new catalog field
means updating the model, a migration, `to_dict()`, `seed.py`, and the template — in that order.

`CartItem` is tied to `user_id`, not a session list. Cart mutations are real POST routes
(`/cart/add/<product_id>`, `/cart/increase/<item_id>`, `/cart/decrease/<item_id>`,
`/cart/remove/<item_id>`) that redirect back to `/cart` — **no JSON/AJAX**, every mutation is a plain
form POST + redirect (see `formaction` usage in `templates/cart.html`), consistent with the rest of
the site. Don't introduce a `/api/...` JSON endpoint unless explicitly asked.

`/place-order` creates `Order` + `OrderItem` rows from the cart, deletes the `CartItem` rows, and
sends a **best-effort** confirmation (email if the user has one, SMS if they have a phone) — a failed
send is logged (`app.logger.warning`) but never blocks or rolls back the order. Keep this best-effort
behavior; a flaky mail server should never break checkout.

### 3. Auth & OTP are real and DB-backed — no mock/demo path

`OtpCode` rows track `contact_type`, `contact_value`, `code`, `expires_at`, `consumed`; a code is
valid only via `OtpCode.is_valid(entered_code)` (unconsumed, matching, unexpired). `_start_otp()`
creates the row then calls `send_otp_sms()`/`send_otp_email()`; on `NotificationError` the just-created
code is marked consumed and the form re-renders with the error text. **Never reintroduce a
`demo_otp`/print-based mock path** — if local testing without real credentials is needed, use Twilio
test credentials or a local SMTP debug server, not a code path that leaks the OTP to the page.

Google Sign-In verifies the token (`id_token.verify_oauth2_token(...)`, catch `ValueError` →
re-render with `error=...`) then finds-or-creates a `User` by `google_sub`/`email`. Session only
stores `authenticated` and `user_id` — there's no `session["user_identity"]` anymore; look up the
`User` row (`current_user()` in `app.py`) whenever more detail is needed.

### 4. Notifications can fail — always via NotificationError

`notifications.py` functions raise `NotificationError` (never let smtplib/Twilio exceptions escape
raw) when SMS/email isn't configured or a real send fails. Callers decide how to react: OTP send
failures should block and show an error (the code was just invalidated); order confirmation failures
should log-and-continue since the order itself already succeeded. Follow this same split for any new
notification you add — don't let a notification failure block something that already completed.

### 5. Style & route conventions to match

- Form-derived input: `request.form.get("field", "").strip()`, validated inline with early
  `return render_template(..., error="...")` on failure. Missing resource → `abort(404)`.
- `_find_or_create_user_by_*` naming pattern for lookup-or-create helpers; private module-level
  helpers are prefixed with `_`.
- Money fields are `db.Numeric`, converted to `float()` only at the `to_dict()`/template boundary.
- Model classes expose a `to_dict()` (and sometimes `to_display_dict()` for a slightly different
  template-facing shape, see `OrderItem`) rather than templates reaching into SQLAlchemy objects
  directly for anything non-trivial.

## Adding a new route — checklist

1. Onboarding: does it need to be reachable pre-auth? If so, add the endpoint (function) name to
   `ONBOARDING_EXEMPT_ROUTES`.
2. Data: does it need a new/changed model? Update `models.py`, then
   `flask --app app db migrate -m "..."` + `flask --app app db upgrade`. Review the autogenerated
   migration before committing.
3. Write the view: parse/validate form input defensively, `abort(404)` or re-render with
   `error=...` on failure, keep `to_dict()` shapes stable for templates that already exist.
4. Template: extend `base.html` unless it's an onboarding step (`auth.html`/`otp.html` are standalone
   documents; the location step is a modal partial rendered inside `index.html` instead — see below).
   Reuse `templates/partials/` macros.
5. If it sends a notification, route it through `notifications.py` with a `NotificationError` catch,
   and decide deliberately whether a failure should block the action or just log.

## Known gotchas

- **`ONBOARDING_EXEMPT_ROUTES` is keyed by endpoint name, not URL path.**
- `auth.html`/`otp.html` are standalone documents, not `{% extends "base.html" %}` — keep their
  Tailwind config in sync manually if `base.html` changes. The location step is different: it's a
  modal (`templates/partials/location_modal.html`) conditionally rendered inside `index.html` when
  `session.get("location")` is falsy, so it extends `base.html` normally — no separate `/location`
  page exists anymore. `enforce_onboarding_gate()` reflects this: missing location redirects every
  route to `index`, not to `location_picker`.
- `seed.py` is the source of truth for catalog contents — don't hand-insert catalog rows elsewhere.
- Tailwind `peer`/`peer-checked` selector groups need each `input.peer` + label in its own wrapping
  container (see the fix already applied in `templates/product.html`).

## Out of scope / ask before doing

- Splitting `app.py` into blueprints.
- JSON/REST API endpoints alongside the HTML routes.
- Swapping Twilio/SMTP for a different provider — ask which one first; `notifications.py` is
  structured so a swap only touches that file plus `config.py`.
