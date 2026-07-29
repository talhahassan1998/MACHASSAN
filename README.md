# Machassan

A McDonald's-inspired fast-food ordering site: browse the menu, build a cart, check out, and track your order. Includes a free, locally-run voice ordering assistant powered by [Ollama](https://ollama.com) — no paid API key required.

Built as a Flask app with Jinja2 templates, Tailwind CSS (via CDN, no build step), and a Postgres database via SQLAlchemy.

## Features

- Location picker (Google Maps) → phone/email/Google sign-in with OTP verification
- Menu browsing, product detail pages with size/extras selection, cart, checkout, order tracking, profile/order history
- Voice ordering assistant: tap the mic, speak naturally ("add a burger to my cart", "open menu", "checkout"), and it acts on the real cart via a local LLM

## Requirements

- Python 3.11+
- PostgreSQL
- [Ollama](https://ollama.com) (for the voice assistant — optional, the rest of the site works without it)

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env   # fill in values, see below
flask --app app db upgrade   # run migrations
flask --app app seed-db      # seed sample products/categories/deals
python app.py                 # or: flask --app app run --debug
```

Runs at `http://127.0.0.1:5000` with the debug reloader enabled.

### Environment variables

Copy `.env.example` to `.env` and fill in real values. Every integration degrades gracefully when unset (documented inline in `.env.example`):

| Variable | Required for | If unset |
|---|---|---|
| `DATABASE_URL` | Everything | App won't start |
| `FLASK_SECRET_KEY` | Session signing | Falls back to an insecure dev default |
| `GOOGLE_MAPS_API_KEY` | `/location` map | Renders a "map unavailable" placeholder |
| `GOOGLE_OAUTH_CLIENT_ID` | Google Sign-In | Button renders disabled |
| `FIREBASE_*` | Phone sign-in (OTP via Firebase) | Phone tab renders disabled |
| `SMTP_*` | Email sign-in (OTP) + order confirmation emails | Email sign-in disabled |
| `OLLAMA_HOST`, `OLLAMA_MODEL`, `OLLAMA_TEMPERATURE` | Voice assistant | — |
| `VOICE_ASSISTANT_ENABLED` | Voice assistant | Set to `false` to hide the mic widget entirely |

### Voice assistant setup

The voice ordering assistant runs entirely locally via Ollama — free, no API key, no per-request cost.

```bash
# Install Ollama: https://ollama.com/download
ollama pull qwen2.5:3b
```

`qwen2.5:3b` is the smallest model that reliably calls tools correctly on CPU-only hardware in testing — smaller models (e.g. `qwen2.5:1.5b`) frequently fail to call a tool at all or hallucinate having taken an action. If you have a GPU, a larger model (e.g. `llama3.1:8b`) will be both faster and more capable; set `OLLAMA_MODEL` accordingly.

Speech-to-text and text-to-speech run in the browser via the Web Speech API (Chrome/Edge) — no server-side audio processing.

## Database

- ORM: SQLAlchemy via Flask-SQLAlchemy; migrations via Flask-Migrate (Alembic)
- `flask --app app db upgrade` — apply migrations
- `flask --app app db migrate -m "..."` — generate a new migration after changing `models.py`
- `flask --app app seed-db` — seed/upsert sample `Category`, `Product`, and `Deal` rows from `seed.py`

## Architecture notes

- **Onboarding gate**: `enforce_onboarding_gate()` in `app.py` (`@app.before_request`) redirects to `/auth` → `/otp` until `session["authenticated"]` is set; once authenticated, a missing `session["location"]` redirects every route to `/` (`index`), where a location-picker modal renders on top of the homepage until a location is confirmed. Routes exempt from the gate are listed by Flask endpoint name in `ONBOARDING_EXEMPT_ROUTES`.
- **OTP delivery** is real (Twilio SMS / SMTP email) — see `notifications.py`; a failed send surfaces an inline error rather than a mock code.
- **Templates**: `templates/base.html` is the shared site shell; `auth.html`/`otp.html` are standalone documents (no navbar/footer) since they render before onboarding completes. The location step is a modal partial (`templates/partials/location_modal.html`) rendered inside `index.html` instead of its own page. Reusable pieces live in `templates/partials/` as Jinja macros.
- **Voice assistant** (`voice_assistant.py`, a Flask blueprint at `/api/assistant`): a small, fixed tool set (`addToCart`, `removeFromCart`, `navigateTo`) exposed to the local LLM via Ollama's tool-calling API, plus a fast keyword-based router for checkout phrases that bypasses the LLM entirely. Kept intentionally small — local models on CPU-only hardware become unreliable at tool selection past 3-4 simultaneous tools.
- **Rate limiting**: Flask-Limiter caps the voice assistant's `/api/assistant/turn` endpoint at 20 requests/minute per IP.

## No test suite

There is no test suite, linter, or build step configured in this repo.
