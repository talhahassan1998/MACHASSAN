# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Machassan is a McDonald's-inspired fast-food ordering site UI, built as a single-file Flask app (`app.py`) with Jinja2 templates and Tailwind CSS (loaded via CDN, no build step). There is no database — all product/deal/order data lives as Python literals at the top of `app.py`. This is a frontend/UX prototype, not a production backend: cart mutations, checkout, and order placement are cosmetic or session-only, not persisted.

## Running the app

```bash
pip install -r requirements.txt
python app.py            # or: flask --app app run --debug
```

Runs on `http://127.0.0.1:5000` with the reloader/debugger enabled (`app.run(debug=True)`).

There is no test suite, linter, or build step configured in this repo — don't invent commands for these.

### Required environment

Copy values into a `.env` file at the repo root (already gitignored) — the app calls `load_dotenv()` on startup:

```
GOOGLE_MAPS_API_KEY=...       # Maps JavaScript API + Places API, used on /location
GOOGLE_OAUTH_CLIENT_ID=...    # OAuth 2.0 Client ID, used for Google Sign-In on /auth
FLASK_SECRET_KEY=...          # session signing key
```

If `GOOGLE_MAPS_API_KEY` is unset, `/location` renders with a "map unavailable" placeholder instead of failing. If `GOOGLE_OAUTH_CLIENT_ID` is unset, the Google Sign-In button renders disabled. Both keys are exposed to templates only via `app.jinja_env.globals` (`google_maps_api_key`, `google_oauth_client_id`) — never hardcode them elsewhere.

## Architecture

### Onboarding gate precedes the whole app

`app.py`'s `enforce_onboarding_gate()` (`@app.before_request`) redirects any request to `/location` or `/auth` unless two session flags are set: `session["location"]` and `session["authenticated"]`. Routes exempt from the gate are listed explicitly in `ONBOARDING_EXEMPT_ROUTES` by **endpoint name** (the Flask function name, not the URL path — e.g. `location_picker`, not `location`). When adding a new route that should be reachable pre-onboarding, add its function name to that set.

The onboarding flow is: `/location` (Google Maps picker) → `/auth` (phone/email/Google) → `/otp` (6-digit code, phone/email only — Google Sign-In skips straight to `authenticated=True`) → back to whichever page originally triggered the redirect chain (usually `/`).

OTP delivery is fully mocked: codes are generated with `random.randint`, "sent" via `print()` (no real SMS/email provider), and also shown directly in the `/otp` page itself via a `demo_otp` template variable — this is intentional so the flow is testable without wiring Twilio/SendGrid. Any 6 digits matching `session["pending_otp"]` succeed.

The three onboarding templates (`location.html`, `auth.html`, `otp.html`) are **standalone HTML documents**, not `{% extends "base.html" %}` — they don't get the site navbar/footer, and each repeats its own `<head>` (Tailwind CDN + config + Google Fonts). Keep them in sync manually if the Tailwind theme config in `base.html` changes.

### Everything else is mock-data-driven Jinja rendering

`app.py` defines all content as module-level Python structures — `CATEGORIES`, `PRODUCTS` (~14 items), `DEALS` (3, color-coded red/black/yellow), `CART_ITEMS`, `ORDER_STEPS`, `USER`, `ORDER_HISTORY` — computed once at import time (e.g. `_compute_summary()` for cart totals, `PROGRESS_PERCENT` for order tracking, `status_classes`/`classes` precomputed per item rather than branching in Jinja). Routes just slice/filter these and pass them to `render_template`. There is no persistence layer; cart quantity changes in the UI (via `static/js/cart.js`) are DOM-only and reset on reload.

`templates/base.html` is the real site shell (navbar, footer, floating mobile cart button, Tailwind config with the `machassan-red` / `machassan-yellow` / `machassan-dark` / `machassan-light` custom colors). All non-onboarding pages (`index.html`, `menu.html`, `product.html`, `cart.html`, `checkout.html`, `tracking.html`, `profile.html`) extend it.

Reusable pieces live in `templates/partials/` as **Jinja macros** (`{% macro render(...) %}` in `product_card.html`, `category_card.html`, `deal_card.html`, `order_summary.html`), imported per-template with `{% import "partials/x.html" as x %}` — not plain `{% include %}`, because they take parameters. `_macros.html` holds the shared `button()`/`text_input()`/`textarea_input()` macros used for the design system's buttons and form fields; import it wherever those are needed rather than hand-writing Tailwind class strings again.

### Images

Product/deal/hero images are **hotlinked Unsplash URLs** stored directly in the mock data dicts (not local files) — the app needs internet access for images to load. `static/img/placeholders/` contains an older set of local SVG gradient+emoji placeholders that are no longer referenced anywhere but are kept on disk as an offline fallback; nothing currently points at them. All image references in templates go through the `image_url()` Jinja global (registered in `app.py`), which passes through `http(s)://` URLs unchanged and otherwise resolves local paths via `url_for('static', ...)` — always use `image_url(x.image)`, not `url_for('static', filename=...)` directly, when rendering a product/deal/cart-item image.

### Client-side JS is vanilla, scoped per page

- `static/js/main.js` — mobile nav hamburger toggle, loaded on every page.
- `static/js/menu-filter.js` — category tab filtering on `/menu`, toggles `hidden` on product cards via `data-category`/`data-category-tab` attributes. Purely client-side; no server round-trip.
- `static/js/cart.js` — quantity +/- steppers and line-item removal on `/cart` and `/product/<id>`, recomputes subtotal/tax/total in the DOM (`data-cart-row`, `data-qty`, `data-summary-*` attributes). Cosmetic only — a page reload reverts to the mock `CART_ITEMS` data.

Page-specific scripts are pushed via `{% block scripts %}` in `base.html`, not loaded globally.

### Known UI/Tailwind gotcha already fixed once

When building radio/checkbox "pill" selectors styled with Tailwind's `peer` + `peer-checked:`, each `input.peer` + its `label` must be wrapped in its own container. If multiple `.peer` siblings share one parent (e.g. a `flex` row of size options), `peer-checked:` on a later label matches based on *any* preceding checked peer, not just its own paired input — see the size-selector fix in `templates/product.html` for the pattern to follow when adding similar controls.
