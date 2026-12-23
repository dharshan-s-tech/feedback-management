# Contributing to Opsdesk

Thank you for your interest in contributing to **Opsdesk**!

## Development Setup

1. **Prerequisites**:
   - Docker & Docker Compose (for PostgreSQL 16 and Redis 7)
   - Python 3.12+
   - Node.js 22+

2. **Start Infrastructure**:
   ```bash
   docker compose up -d postgres redis
   ```

3. **Backend**:
   ```bash
   cd backend
   pip install -r requirements-dev.txt
   alembic upgrade head
   uvicorn app.main:app --reload --port 8000
   ```

4. **Frontend**:
   ```bash
   cd frontend
   npm ci
   npm run dev
   ```

## Running Checks Before Opening a PR

- **Backend tests** (requires PostgreSQL on `127.0.0.1:5439` and Redis on `127.0.0.1:6379`):
  ```bash
  cd backend
  pytest tests -v
  ```
- **Frontend lint & build**:
  ```bash
  cd frontend
  npm run lint
  npm run build
  ```

## Pull Request Guidelines

- Keep PRs focused on a single feature or bug fix.
- Never commit `.env` files, credentials, tokens, or local `vault_storage/` files.
- Add or update tests in `backend/tests/` for any API or permission changes.
- Update relevant documentation in `README.md` or `md/` when changing configuration or architecture.
