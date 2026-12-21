# GlobalMatch API (Django)

JSON API for the GlobalMatch matchmaking app: accounts, packages with
server-side like/message quotas, likes/passes, matches, chat, notifications,
blocks/reports, and the admin panel data.

Note: in the delivered zip the env template is named ".env.example" and the
ignore file ".gitignore" (plain names in the workspace copy only).

## Deploy on Vercel

1. Create a PostgreSQL database (for example Neon or Supabase) and copy its
   connection string.
2. Import this repository in Vercel (Framework Preset: Other — the included
   vercel.json routes every request to Django).
3. Set these Environment Variables in Vercel:
   - SECRET_KEY — a long random string
   - DATABASE_URL — your PostgreSQL URL
   - ALLOWED_HOSTS — your Vercel domain(s), comma-separated
   - CORS_ALLOWED_ORIGINS — your frontend origin(s), comma-separated
   - CRON_SECRET — a long random string (used by the daily expiry cron)
   - RESET_ECHO — leave unset/False in production (when enabled, reset codes
     are returned in API responses instead of being emailed; local demos only)
   - DEV_TOOLS_ENABLED — leave unset/False in production
4. Run the database migrations once against the production database:

       DATABASE_URL="postgresql://..." python manage.py migrate
       DATABASE_URL="postgresql://..." python manage.py seed_packages

5. Optional: create an admin with "python manage.py createsuperuser".
   Staff accounts (is_staff) power the in-app Admin panel.

Package expiry runs daily via the Vercel Cron in vercel.json (it calls
/api/cron/expire-packages/ with your CRON_SECRET). Expiry and 3-day renewal
reminders are also applied lazily as users use the app.

## Local development

    python -m venv venv
    source venv/bin/activate        (Windows: venv\Scripts\activate)
    pip install -r requirements.txt
    cp .env.example .env            (defaults are demo-friendly)
    python manage.py migrate
    python manage.py seed_packages
    python manage.py runserver

The API is served at http://127.0.0.1:8000/api/ (health check: /api/health/).

## Notes

- Payments are demo checkout: purchasing a package records a settled payment
  and activates it for 30 days. Wire a real provider (Stripe etc.) in
  POST /api/packages/purchase/ before charging users.
- Password reset codes are returned in the response only when
  RESET_ECHO=True (local demo). For production, email the code instead.
- Photo uploads (POST /api/me/photos/upload/) return the image as a data URL
  stored on the user profile — fine for demos. For production storage, save
  to S3-compatible storage and return that URL instead.
- Auth uses bearer tokens (Authorization: Bearer <token>) returned by
  register/login; tokens are stored hashed (sha256) in the database.

## SEO landing pages & newsletter

Server-rendered public pages (great for search engines — no JavaScript
needed to read them):

- `/blog/` — all published posts
- `/blog/<slug>/` — a single post (title, meta description, Open Graph tags)
- `/sitemap.xml` and `/robots.txt` — generated automatically

### Posting (every few days)

1. Open Django admin → **Posts** → Add post: title, body, optional excerpt
   and SEO meta fields. The slug is generated from the title if left blank.
2. Tick **Is newsletter** when the post should also be emailed.
3. Set status to **Published** (or select posts and use the
   "Publish selected posts" action). Publishing is what triggers the send.

### How newsletter sending works

- The subscriber list is automatic: everyone who submitted the footer
  newsletter form (`POST /api/newsletter/subscribe/`) and has not
  unsubscribed. New subscribers are included from the next newsletter post;
  unsubscribed emails are always excluded.
- Each post is emailed **at most once** — re-saving or re-publishing never
  duplicates. Sends are logged under admin → **Newsletter sends**
  (recipients, sent/failed counts). Failed/skipped sends can be re-run with
  the "Re-send newsletter" action on the post.
- Every email contains a personal unsubscribe link
  (`/newsletter/unsubscribe/<token>/`) which asks for confirmation before
  unsubscribing. `POST /api/newsletter/unsubscribe/` also accepts
  `{token}` or `{email}`.

### Email (SMTP) settings — add later in admin

Admin → **Email settings** is a single record you can edit any time:
backend (SMTP/console/file/in-memory), host, port, username, password
(blank = keep saved password), TLS/SSL, from name/address, reply-to.
Use **Send test email** on that page to verify. Until SMTP is configured,
publishing still works — the send is recorded as "skipped" and can be
re-sent after you save the settings. Environment variables `EMAIL_*` /
`DEFAULT_FROM_EMAIL` / `SITE_BASE_URL` remain supported as fallbacks.
