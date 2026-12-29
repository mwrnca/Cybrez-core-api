# CYBREZ Core API

The backend of CYBREZ, made with FastAPI and PostgreSQL. The website is in the
separate repo `cybrez-web`.

CYBREZ is one shared core (people, projects, tasks, calendar, messages) plus
modules for schools, hotels, restaurants and logistics companies.

## Where to find things

| File | What it is for |
|---|---|
| [NOTES.md](./NOTES.md) | What works, what does not, and how to test by hand |
| [BACKUP.md](./BACKUP.md) | How to back up and restore |
| [DEPLOY_CHECKLIST.md](./DEPLOY_CHECKLIST.md) | What to set before going live |
| [SEED_DATA.md](./SEED_DATA.md) | Demo accounts for local testing only |
| `cybrez-web/docs/USER_GUIDE.md` | How to use the website |
| `cybrez-web/PRODUCT.md`, `IDEAS.md` | The plan, and ideas for later |
| `STATUS.md`, `docs/BUILD_LOG.md` | Old history. You do not need them. |

## First-time setup (Windows)

You need Python 3.12, and PostgreSQL running in WSL or on Windows.

1. Start PostgreSQL and make an empty database. In Ubuntu (WSL):

   ```sh
   sudo service postgresql start
   sudo -u postgres createdb cybrez
   ```

2. Install, in PowerShell:

   ```powershell
   cd C:\CYBREZ\Cybrez-core-api
   py -3.12 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   Copy-Item .env.example .env
   ```

3. Open `.env`. Put your own database password in `DATABASE_URL` and make a new
   `SECRET_KEY`. The file says how. Never commit `.env`.

4. Create the tables:

   ```powershell
   .\.venv\Scripts\python.exe -m alembic upgrade head
   ```

## Start it

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

It runs at `http://localhost:8000`. Every API address is listed, and can be
tried, at `http://localhost:8000/docs`.

## Tests

The tests use their own database called `cybrez_test`, and **delete everything
in it**. Make it once with `sudo -u postgres createdb cybrez_test` in WSL.

```powershell
.\.venv\Scripts\python.exe -m pytest
```

## How the code is organized

| Folder | What is in it |
|---|---|
| `app/api/v1/endpoints` | The API addresses, one file per subject |
| `app/services` | The rules and the work behind them |
| `app/repositories` | Older database queries |
| `app/models` | The database tables |
| `app/schemas` | What may be sent in and out |
| `app/core` | Shared rules: roles, organization access, login, rate limits |
| `alembic/versions` | Database updates, in order |
| `scripts` | Backup, and the daily reminder emails |
| `tests` | Automatic tests |

## Rules to keep

- **Roles**, from most to least power: owner, admin, manager, employee, viewer,
  student.
- **Every request for organization data must check membership first.** Newer
  code does this with `require_organization(...)` in
  `app/core/organization_access.py`. It also checks the organization type.
- Find records with `find_record(...)`, which only looks inside that
  organization.
- When you change a model, make a database update and read it before running it:

  ```powershell
  .\.venv\Scripts\python.exe -m alembic revision --autogenerate -m "what changed"
  ```

- Add a test that another organization and the wrong role are refused.

## Add a module for a new kind of business

Use the hotel as the example: `app/models/hotel.py`, `app/schemas/hotel.py`,
`app/api/v1/endpoints/hotel.py` and `tests/test_hotel.py`. Then:

1. Add the models to `app/models/__init__.py` and the router to
   `app/api/v1/router.py`.
2. Add its numbers and setup steps in
   `app/services/organization_dashboard_service.py`.
3. On the website, add a folder in `src/features`, a line in
   `src/constants/modules.ts` and a route in `src/routes/AppRoutes.tsx`.
