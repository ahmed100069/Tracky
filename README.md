# Tracky

Tracky is a mobile-first workout, lift-history, and daily nutrition tracker built with FastAPI, Jinja2, HTMX, Alpine.js, and Supabase Postgres. It includes a session-aware workout logger, weight-unit preference, historical set comparisons, nutrition logs and staples, and an installable PWA shell.

## Local setup

1. Create a Supabase project. In **Project Settings → API**, copy the project URL, anon key, and JWT secret. Use the project's Postgres connection string (pooler connection is also supported).
2. Run [`schema.sql`](./schema.sql) in the Supabase SQL Editor.
3. Configure and install:

   ```powershell
   py -3.11 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   Copy-Item .env.example .env
   # Fill in the four Supabase/database values in .env
   python -m pip install -r requirements.txt
   uvicorn app.main:app --reload
   ```

4. Open <http://127.0.0.1:8000>, create an account, and sign in. Supabase email confirmation may need to be enabled/disabled in the Supabase Auth settings during local development.

## Deploy to Render

1. Connect the project repository to Render and create a Blueprint from `render.yaml`.
2. Enter the four prompted secret values from Supabase: `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_JWT_SECRET`, and `DATABASE_URL`. Do not commit `.env`; keep the Render values in its environment-variable settings.
3. Render uses `uvicorn app.main:app --host 0.0.0.0 --port $PORT` and checks `/health`.

## Deploy to Vercel

1. Import the project repository as a Vercel project. Vercel's Python runtime auto-detects the FastAPI application at `app/main.py`; use the project root as the Root Directory.
2. Add `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_JWT_SECRET`, `DATABASE_URL`, and `APP_ENV=production` in **Project Settings → Environment Variables**. Add them to the environments you intend to deploy (Production and Preview as appropriate); never commit `.env`.
3. Redeploy after setting environment variables. Vercel serves the app at its generated HTTPS domain.

## Supabase settings for hosted deployments

- Apply `schema.sql` before deploying. Set Supabase Auth's Site URL to the primary deployed HTTPS origin and add each deployed origin to its allowed redirect URLs.
- The app currently verifies Supabase HS256 tokens using `SUPABASE_JWT_SECRET` (the legacy JWT secret). Projects using asymmetric signing keys need JWKS-based verification instead.
- For Vercel's serverless connections, use the Supabase connection URI shown for a compatible pooler if direct database connections are unavailable or the database connection limit is reached.

## Notes

- Set rows and nutrition records are user-scoped in the application and protected by database RLS. The PostgreSQL connection uses a transaction-local Supabase-compatible `auth.uid()` claim.
- The service worker caches static assets and retains an offline sign-in shell. Workout/nutrition writes require a network connection.
- Tailwind, HTMX, and Alpine are loaded from their public CDNs; an internet connection is needed for those libraries on first use.
