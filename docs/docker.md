# Docker deployment

## Start locally

1. Copy `.env.docker.example` to `.env.docker` and replace both placeholder values.
2. Load its values in your shell, then run:

```powershell
Get-Content .env.docker | ForEach-Object { $name, $value = $_ -split '=', 2; Set-Item -Path "Env:$name" -Value $value }
docker compose up --build
```

The frontend is served on `http://localhost:3000`; FastAPI documentation is at `http://localhost:8000/docs`.

## Production note

Do not expose the database port publicly. Put the frontend and backend behind HTTPS-capable reverse proxy infrastructure, supply secrets through the deployment platform, and back up the PostgreSQL volume before upgrades.
