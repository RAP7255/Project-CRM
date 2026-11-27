# Database migrations

New installations use Alembic, rather than application startup, to create and update database tables.

## Fresh database

```powershell
cd backend
.\venv\Scripts\alembic.exe upgrade head
```

## Existing local database

The current `ai-crm` database was initialized before migrations were introduced. Its schema matches the first migration, so register it without recreating tables:

```powershell
cd backend
.\venv\Scripts\alembic.exe stamp head
```

Use `alembic revision --autogenerate -m "describe change"` for each future schema change, review the generated migration, then run `alembic upgrade head`.
