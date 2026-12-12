# Docker deployment

## Start locally

1. Copy `.env.docker.example` to `.env.docker` and replace both placeholder values.
2. Load its values in your shell, then run:

```powershell
Get-Content .env.docker | ForEach-Object { $name, $value = $_ -split '=', 2; Set-Item -Path "Env:$name" -Value $value }
docker compose up --build
```

The frontend is served on `http://localhost:3000`; FastAPI documentation is available at `http://localhost:8000/docs` only when `DOCS_USERNAME` and `DOCS_PASSWORD` are set. Visitors sign in through the branded `/docs-login` page, which issues a signed, HttpOnly session cookie; there is no Basic-auth fallback. Use `DOCS_PATH`/`OPENAPI_PATH` to move the docs off the default paths and `DOCS_LOGIN_PATH`/`DOCS_LOGOUT_PATH` to move the sign-in routes.

## Production note

Do not expose the database port publicly. Put the frontend and backend behind HTTPS-capable reverse proxy infrastructure, supply secrets through the deployment platform, and back up the PostgreSQL volume before upgrades.
