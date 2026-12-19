# Neon staging database

The React frontend and FastAPI backend continue running on Render. Only the
PostgreSQL provider changes. Existing authentication and SQLAlchemy/asyncpg stay in use.

## Linked environment

| Setting | Value |
| --- | --- |
| Organization | `org-round-credit-14565700` |
| Project | `winter-unit-99291274` |
| Region / PostgreSQL | AWS Singapore / PostgreSQL 18 |
| App database branch | `staging` (`br-broad-pond-bifxaeko`) |
| Database | `neondb` |
| Agent | `codex` |

The separate default branch, `production`, is not the staging application's database.
The staging branch has no expiration. `neon.ts` keeps the default branch and staging
out of its seven-day expiration policy for new preview branches.

## Local development

The setup workspace has a gitignored `.neon` context pinned to staging and a
gitignored `.env` containing its database URL. Neither contains a value that belongs
in a commit. `.env` is restricted to its owner. Another checkout or computer must
configure its own credentials. A Neon plugin connection does not authenticate the
separate CLI automatically.

The CLI initialization command for an authenticated developer is:

```sh
neon init -y --agent codex --org-id org-round-credit-14565700 --project-id winter-unit-99291274
neon checkout staging
```

Check the selected branch before applying migrations. Initialization initially links
the default branch, so switch to staging before making application data changes.
Keep credentials in `.env` or a secret store. Do not paste a connection string into
issues, PRs, terminal logs, or frontend variables.

This backend uses asyncpg. Use its compatible connection format with certificate
and hostname validation:

```dotenv
DATABASE_URL=postgresql+asyncpg://ROLE:PASSWORD@DIRECT_NEON_HOST/neondb?ssl=verify-full
```

The placeholders are not credentials. Neon console's libpq `channel_binding` query
option is not accepted by asyncpg; select a driver-compatible connection string.
Keep encoded credentials intact and retain TLS certificate/hostname validation.
Application settings also normalize `postgresql://` and `sslmode=verify-full`.
For `verify-full`, the backend supplies Python's default SSL context so the system
CA store is used with certificate and hostname checks. It does not depend on
`~/.postgresql/root.crt` being present in the container.

Use the direct endpoint for Alembic and backups. The current Render startup runs
Alembic followed by Uvicorn with one `DATABASE_URL`, so this setup uses that direct
endpoint and SQLAlchemy's existing connection pool. Do not switch this variable to
a transaction pooler while migrations use a session advisory lock. If pooled runtime
connections are needed later, first add a separate direct migration URL.

`npm ci` installs the pinned development dependencies for `neon.ts`. FastAPI still
uses `uv sync --frozen`; Node packages are not part of the API runtime image.
The local Docker Compose `.env.example` continues targeting its local `db` service.
Run the backend directly when using the remote Neon `.env`, rather than treating it
as the full Compose configuration.

## Schema initialization and verification

The new staging database was empty. Its schema was initialized from a schema-only
dump of a disposable PostgreSQL 18 database after running the repository's Alembic
migrations through `0005` and passing `alembic check`. Only CREATE statements,
constraint/sequence ALTER statements, and the matching Alembic version were imported
into Neon in one transaction. No existing Neon data was replaced.

The resulting database has the seven application tables and `alembic_version`.
Future schema updates continue through Alembic:

```sh
uv run alembic upgrade head
uv run alembic check
```

An empty initialized schema is not a migration of the old users or progress.

## Preserve existing data before switching Render

The legacy Render database `dpg-dbuhtm1srm7s73eu7rq0-a` was observed suspended
with a billing suspender and an expiration timestamp of
`2026-12-18T03:43:20Z`. Its data has not been exported or verified recoverable.
The new Neon staging database currently contains no old account or progress data.

1. Recover access to the original database, or locate a usable backup. A paid
   recovery/upgrade requires the owner's approval. If recovery is unavailable,
   explicitly decide whether starting with an empty database is acceptable.
2. Pause application writes during the final export. Take an encrypted/restricted
   backup through a direct connection and restore into an isolated migration branch
   first. Restore the source schema with its matching Alembic revision, then upgrade;
   do not overwrite a newer revision with an older dump.
3. Compare users, progress, study events, mock exams and study plans. Verify IDs,
   foreign keys and sequence positions. Preserve password hashes so accounts retain
   their passwords. Do not copy records through browser/localStorage.
4. After validation, promote the verified destination to staging, or restore the
   validated data into staging before enabling writes. Never merge data by simply
   replacing a branch with a stale snapshot.
5. Update only the API service's `DATABASE_URL` in **Render → English Reps → staging
   → english-reps-api-staging-uvmg → Environment**. Keep the value secret. Deploy
   and verify migrations, readiness, login and progress persistence from two devices.
6. Retain the original database/backup until acceptance. After writes resume on Neon,
   rolling back requires reconciling those new writes; changing the URL alone is not
   a safe data rollback.

`render.yaml` changes `DATABASE_URL` from `fromDatabase` to `sync: false` so a future
Blueprint sync will not rebind it to the old Render database. Existing services still
need their value changed explicitly; merging this file does not migrate data or
switch the live connection. The legacy database declaration remains for recovery,
and this setup does not delete it or apply a Blueprint sync.

## Verification limits

The Neon MCP connection verified the branch, schema and Alembic revision. The setup
Cloud environment blocks direct outbound access to Neon hosts, so a direct asyncpg
connection and end-to-end cloud app flow still need verification in an allowed
environment or after an approved Render cutover. GitHub/Neon plugin authentication
does not grant network access to the local CLI.
