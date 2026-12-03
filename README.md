# rent — Paris rental hunter

Watches **Crous, Lokaviz, Leboncoin, PAP and La Carte des Colocs**, scores every
listing against your searches (budget, rent control, scam signals, AI reading),
alerts you within minutes, prepares personalised applications, and sends them
**from your own browser** through the rent extension.

```
backend/    FastAPI + worker (Python 3.12, uv)    → the API every client uses
frontend/   React + Vite dashboard                → talks only to /api
extension/  Browser extension (Chrome/Edge/Firefox, MV3) → sends applications in YOUR browser
            (the mobile app and the Telegram bot will be more clients of the same API)
```

## Two editions, one codebase

| | **hosted** (default) | **local** (`RENT_MODE=local`) |
|---|---|---|
| Who | many users on one server | just you, on your computer |
| Login | register / log in (first account = admin) | none |
| Database | PostgreSQL (SQLite works for testing) | SQLite |
| Settings | the server's `.env` holds **app** settings only; each user sets their own searches, dossier, PRIM key, mailbox and AI keys in the app | same, one user |

Switching an existing single-user install to hosted: start it, **register**: the first account
becomes admin and adopts everything that was there (searches, dossier, applications, settings).

## Run it from source

For a fresh Windows PC without Python or Node.js, follow [run.md](run.md) and run `.\run.ps1`
to install the prerequisites and start the local edition.

```powershell
# once
cd backend;  uv sync;  uv run playwright install chromium
cd ../frontend;  npm install

# every time (two terminals), or just .\start.ps1
cd backend;  uv run rent serve          # API on :8000 + worker
cd frontend; npm run dev                # dashboard on http://localhost:5173
```

Configuration: `backend/.env` (see `backend/.env.example`), app-level only. Schema changes are
migrated automatically on startup (tables and columns are added; nothing is deleted).

## Deploy it (thousands of users)

```bash
cp .env.example .env              # SECRET_KEY, POSTGRES_PASSWORD, RENT_APP_URL, DOMAIN
docker compose up -d --build      # PostgreSQL + API (+ built dashboard) + worker
docker compose --profile https up -d   # + Caddy with automatic HTTPS
```

Why it scales: platforms are crawled **once for everybody** (a few broad queries built from the
union of all searches: "crawl once, match many"), then each new listing is matched against each
user's searches in the database. Sending costs the server nothing: it happens in users' browsers.
The API is stateless (sessions in PostgreSQL) so you can run several API replicas; keep **one** worker.

Security: scrypt password hashes, httpOnly + SameSite session cookies (Secure on HTTPS), CSRF
header check, login lockout + rate limits, per-user data isolation (someone else's id answers 404),
secrets encrypted at rest (Fernet, from `SECRET_KEY`), private uploads served as attachments with
quotas, SSRF guard on webhooks/AI endpoints/IMAP hosts, security headers + HSTS. Platform passwords
never reach the server.

## The browser extension

Applying used to run in a bot browser on the server. Platforms detect that (Cloudflare/DataDome
challenges that reload forever) and it needed your platform passwords. Now:

* you stay logged in to the platforms **in your own browser**, normally;
* rent queues the application → the extension (polling every 30 s) opens the listing in a tab,
  opens the contact form, fills it and sends it, and reports the result;
* **captcha** or **login page**: the tab comes to the front with a banner, you get a notification,
  it waits for you (≈10 min) and then carries on by itself;
* it tells rent whether you're logged in on each platform, and you're **notified when a platform
  logs you out** (banner in the dashboard too) so you can log in again yourself;
* optional: save a platform login **in the extension** (stays in that browser) to be logged back in
  automatically. "Fill but let me click Send" mode, test runs (fill without sending).

Install it: see **[extension.md](extension.md)** (Chrome / Edge / Brave / Firefox, temporary or
permanent, and how to pair it with your account).

## How it works

```
 platform pollers ─┐                                       ┌─ notify:inbox / ntfy / webhook / email
 e-mail alerts  ───┼─► ingest ─► enrich ─► match ─► EVENT ─┤
 manual URL     ───┘   (dedup)  (geocode,  (per     (durable └─ applier ─► draft ─► (auto + checks) ─► send
                                rent cap,  search)   outbox)
                                scam, AI)
```

* **One poller per platform**, with its own interval, exponential back-off on errors,
  and health shown on the *Sources* page. An error is never mistaken for "0 new listings".
* **First poll of a platform = silent import** of its backlog. Afterwards you're only
  alerted for genuinely new listings.
* **One alert and one application per flat**, even when it matches several searches or
  appears on several platforms (cross-platform duplicate detection).
* **Events are stored before being delivered**: a failing push never loses an
  application, and every consumer retries on its own.
* Raw responses are saved in `backend/data/snapshots/` (7 days). When a site changes
  its layout, copy a snapshot into `backend/tests/fixtures/` and fix the parser
  until `uv run pytest` passes.

### Platforms

| Platform | How listings are read | Sending |
|---|---|---|
| Crous | Internal JSON API (`/api/fr/tools` + `/api/fr/search/{tool}`), active campaigns discovered every cycle | Opens the room, clicks *Réserver*, **stops at payment** and alerts you |
| Lokaviz | HTML; the Anubis anti-bot page is solved once by Playwright, then the cookie is reused | Contact form (MSE login, same account as Crous) |
| Leboncoin | [`lbc`](https://github.com/etienne-hd/lbc) library (internal API, Chrome TLS fingerprint) | Messaging via your logged-in session |
| PAP | HTML via `curl_cffi` (Chrome fingerprint gets past Cloudflare) + e-mail alerts | Contact form |
| La Carte des Colocs | Internal JSON endpoint `/listing_search/list_results` (CSRF token) | Messaging via your logged-in session |

Borrowed ideas: Crous tool discovery and "error ≠ empty" from
[crousScript](https://github.com/Zvki1/crousScript), MSE login from
[crous-accommodation-notifier](https://github.com/SuperMuel/crous-accommodation-notifier),
the job/provider/adapter model from [Fredy](https://github.com/orangecoding/fredy).

> **Sending is experimental.** Each "apply" flow uses text-based selectors because the
> real forms can only be observed while logged in. Use **Dry run** first (opens the page,
> fills the form, takes screenshots, sends nothing), check the screenshots, then enable
> *Auto* per platform.

### Scoring

* **Hard requirements** (budget, surface, type, areas, excluded words) are never traded for nice-to-haves.
* **Rent control**: Paris open data (reference rent per quartier × rooms × era × furnished).
  Coordinates (geocoded via the official Géoplateforme API when only a street is given)
  find the exact quartier. Shows the legal maximum and how much a listing is above it.
* **Scams**: owner abroad, keys by post, payment before visiting, Western Union/PCS,
  fake Airbnb deposits, ID requested upfront, price far below the legal minimum…
* **AI** (optional, any provider): extracts charges, lease type, guarantor/Visale/student
  conditions, documents a landlord can't legally ask for, and more scam signals.
  Listing text is treated as untrusted data. Structured output degrades gracefully:
  strict JSON schema → JSON mode → "answer in JSON" prompt, validated with Pydantic.
* **Commute** to your *Places* (Dossier page): instant estimate from distance, then real
  public-transport journeys via Île-de-France Mobilités PRIM (next weekday 8:30). A max
  time is a hard requirement (estimates only fail when clearly over, +30%).
* **Replies**: reply-notification e-mails ("Nouveau message…") are matched to your sent
  application (URL or quoted listing title) and move it to *Replied*, with an alert.

### Map

* **Feed views:** Grid · List + map (split, like SeLoger/Airbnb) · Full map. Price pins are coloured by
  match score; clusters show the count and the lowest price; hovering a card puts a halo on the map and
  hovering a pin highlights the card. "Search as I move the map" filters the list to the visible area.
* **Location precision is honest:** exact address → solid pin; street only → dashed pin (±200 m);
  arrondissement / town only (common on PAP) → a dashed area bubble that lists the flats inside.
* **Layers** (top-right, remembered): metro, RER, tram, Transilien with official line colours and
  stations, Vélib' with live bike / e-bike / dock counts, arrondissement outlines, your places.
* **Listing drawer:** mini-map (pin, ±200 m circle or highlighted arrondissement) + the nearest
  metro/RER/tram stations with walking time.
* **Search areas** (Searches → edit): click arrondissements, click Île-de-France towns (by département,
  or search "Vincennes", "94300", "11e"), or **draw a zone** freehand. A listing matches if its postcode is
  in a picked area or its position falls inside a drawn zone. Crous, Leboncoin and La Carte des Colocs
  search the picked towns directly.
* Map data is open data cached in `backend/data/geo/` (`uv run rent sync-geo` prefetches it); basemap
  tiles from OpenFreeMap (no key).

### Filters

Budget, size, rooms, bedrooms, type, furnished, arrondissements, location precision, commute time,
freshness, availability date, landlord type, platform, DPE, rent control, scam signals, photos, phone,
applied or not, text search, 6 sort orders. Everything lives in the URL, so a filtered view can be
bookmarked. The same filters are available on `GET /api/listings` and `GET /api/listings/map`.

### Applying safely

* Modes per search × platform: **Alert** (notify only), **Draft** (message prepared,
  you approve), **Auto** (queued for your browser when every check passes).
* Auto-send checks: global pause switch, a paired browser, not logged out of that platform,
  scam score below the threshold, AI analysis done, daily limit, never twice for the same flat.
* Two browsers can never send the same application (atomic claim); a job your browser stops
  reporting on for 20 min becomes **uncertain**.
* **Several guarantors** per person (Visale, parents, family, companies like Garantme…): messages get one
  natural sentence covering all of them, and each listing shows whether their income reaches 3× the rent.
* Messages use **only facts from your Dossier**: a template line whose fact is
  missing is dropped, and the AI is told never to invent anything.
* Documents are **private by default**; only items marked shareable (your DossierFacile
  link) go out, and each application records exactly what it shared.
* A send that can't be confirmed is marked **uncertain** and never retried
  automatically, so the landlord never gets the same message twice.
* The extension's selectors are text-based ("Envoyer un message", "Contacter"…). They were
  ported from the previous bot and tested up to the anti-bot page, but not yet on every
  platform with a logged-in account: run a **Test run** first on each platform.

## CLI

```
uv run rent serve [--no-worker]      uv run rent worker
uv run rent create-admin <email>     uv run rent poll leboncoin [--save]
uv run rent import-url <url>         uv run rent sync-rent-control
uv run rent sync-geo
uv run pytest                        # RENT_TEST_DATABASE_URL=postgresql://… to run on PostgreSQL
```

## Next

* Mobile app + open-source local edition (no login) on the same API
* Publish the extension on the Chrome Web Store / Firefox Add-ons
* Telegram bot as another API client (API tokens already exist)
* Read the platforms' own message inboxes (today replies are detected from e-mail notifications)
* Visit scheduling (detect "visite" proposals in replies → calendar)
