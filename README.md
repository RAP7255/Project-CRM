# AI CRM

An AI-powered CRM for managing leads, contacts, companies, opportunities, sales activities, reminders, and explainable sales assistance.

## Delivered modules

- JWT authentication and role-based access control
- Leads, contacts, companies, and opportunity pipeline APIs
- Lead workspace and pipeline frontend
- Activities, follow-ups, reminders, and in-app notifications
- Role-aware dashboard analytics
- Explainable lead scoring, email drafts, and conversation action extraction
- PostgreSQL migrations, Docker Compose, automated backend regression tests, and GitHub Actions CI

## Run locally

1. Set `DATABASE_URL`, `SECRET_KEY`, and `FRONTEND_URL` in `backend/.env` (use `backend/.env.example` as the template).
2. Install backend packages:

   ```powershell
   cd backend
   .\venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-crm.txt
   .\venv\Scripts\alembic.exe upgrade head
   .\venv\Scripts\uvicorn.exe app.main:app --reload
   ```

3. In another terminal, start the frontend:

   ```powershell
   cd frontend
   npm install
   npm run dev
   ```

Open `http://localhost:3000`. API documentation is available at `http://localhost:8000/docs`.

For containerized setup, see [docs/docker.md](docs/docker.md). For migration workflow, see [docs/migrations.md](docs/migrations.md).
