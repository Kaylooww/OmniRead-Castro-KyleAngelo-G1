# OmniRead

OmniRead is a Django bookstore for ebooks authorized for DRM-free distribution.
Readers can browse the catalog, manage a saved cart, and review the total in
Philippine pesos. Administrators can manage user access and create or edit
ebook listings with private EPUB/PDF uploads.

## Deployment

- [Live OmniRead site](https://omniread-4rir.onrender.com)
- [Final Software Requirements Specification (PDF)](docs/OmniRead-Castro-KyleAngelo-G1-SRS.pdf)

### Test accounts

| Role | Email | Test password |
| --- | --- | --- |
| Administrator | superkyle@admin.com | superkyle |
| Reader | testreader@test.com | dummyaccount |

Sign in as Reader to open **Explore Books** and **Review Cart**. Sign in as
Administrator to open **Manage Ebooks** and **Add ebook**.

### Deployment steps

1. Created a Supabase project for hosted PostgreSQL and a private Storage bucket
   named `ebooks`.
2. Connected this public GitHub repository to a free Render web service using
   [render.yaml](render.yaml). The service deploys from `main`.
3. Configured `DATABASE_URL`, `SUPABASE_URL`, and `SUPABASE_SERVICE_KEY` in
   Render. The Blueprint generates `SECRET_KEY`, sets `DEBUG=False`, and uses
   `ebooks` for `SUPABASE_BUCKET`. Django uses the Render hostname for
   `ALLOWED_HOSTS` and the trusted CSRF origin.
4. Render installs dependencies, runs `python manage.py collectstatic --no-input`
   and `python manage.py migrate`, then starts
   `gunicorn omniread.wsgi:application`. WhiteNoise serves the collected static
   files.
5. Changes reach production through a pull request from `develop` into `main`.
   Render redeploys from `main`.

## Run locally

Create a virtual environment with Python 3.12 and install the requirements.
Commands below use PowerShell.

```powershell
py -3.12 -m venv .venv
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Set `SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS`, and `DATABASE_URL` in `.env`.
Use a PostgreSQL connection URL from your own Supabase project. If your local
copy already uses `.env.local`, Django can load it as a fallback. Shell
environment variables take precedence over both files. Keep both files private.

```powershell
& $python manage.py migrate
& $python manage.py runserver
```

Open http://127.0.0.1:8000, sign up as a reader, and open **Explore Books**.

## Load demo ebooks

On a development database, use a PDF you have permission to distribute.
Keep it outside the public static directory.

```powershell
& $python manage.py seed_cart_demo --pdf "C:\path\to\demo.pdf"
```

Add Demo Ebook A and B to see **PHP 348.00**. Use **Edit selection** to
uncheck A and see **PHP 199.00**. Sign out and back in to confirm B persists.
Remove B to see the empty cart. A second reader starts with an independent cart.

## Run the tests

Use a disposable PostgreSQL instance or test database server. Django creates a
temporary test database and needs a database user with permission to create it.

```powershell
$env:DATABASE_URL = "postgresql://test_user:test_password@127.0.0.1:5432/postgres"
& $python manage.py test
```

Expected result: `Ran 23 tests ... OK`. Tests live in `cart/tests.py` and
`dashboard/tests.py`. Admin ebook tests mock Supabase Storage.

Tests cover registration, login, profile editing, logout and dashboards, plus
cart persistence, role restrictions, cross-account isolation, unavailable
titles, duplicate adds, and stale edits. Project Development 3 added tests for
valid and invalid input, login-required pages, POST-only removal, the custom
403 and 404 pages, GET logout, and contact number validation.
