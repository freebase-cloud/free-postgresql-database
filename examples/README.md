# Examples

One schema — a personal reading log — expressed five ways. Pick whichever
matches your stack; they all target the same three tables, so you can create the
schema with `psql` and then read it back from Go, or push it with Drizzle and
query it from Python.

```
bookshelf.sql                raw SQL: DDL, seed rows, two reporting queries
sqlalchemy_quickstart.py     Python, SQLAlchemy 2.0 + psycopg 3
pgx_quickstart.go            Go, pgx v5 with a pool
drizzle/schema.ts            TypeScript, Drizzle ORM schema
drizzle/drizzle.config.ts    drizzle-kit config reading the DSN from the env
drizzle/query.ts             TypeScript, the same report through Drizzle
prisma/schema.prisma         Prisma datasource + models
```

## One environment variable

Everything reads `FREEBASE_DSN` (Prisma reads `DATABASE_URL`, which is its own
convention):

```bash
export FREEBASE_DSN='postgresql://USER:PASSWORD@HOST:5432/DBNAME?sslmode=require'
```

No file in this repository contains a connection string, and none should.

## Running them

**SQL** — creates the tables and prints a progress report:

```bash
psql "$FREEBASE_DSN" -f bookshelf.sql
```

**Python**:

```bash
pip install "sqlalchemy>=2.0" "psycopg[binary]"
python3 sqlalchemy_quickstart.py
python3 sqlalchemy_quickstart.py --log "Eloquent" --pages 25 --minutes 40
```

**Go**:

```bash
go mod init bookshelf && go get github.com/jackc/pgx/v5
go run pgx_quickstart.go
go run pgx_quickstart.go -log "Algorithms" -pages 12
```

**Drizzle**:

```bash
cd drizzle
npm i drizzle-orm postgres && npm i -D drizzle-kit tsx
npx drizzle-kit push
npx tsx query.ts
```

**Prisma**:

```bash
cd prisma
npm i -D prisma && npm i @prisma/client
echo "DATABASE_URL=\"$FREEBASE_DSN\"" > .env
npx prisma db push
npx prisma studio
```

## The schema

```
shelves ──< books ──< reading_sessions
```

`books.details` is a `jsonb` column with a GIN index on it. It is there because
irregular metadata is the usual reason people reach for Postgres over SQLite,
and because it exercises a feature that a wire-protocol-compatible host either
supports properly or does not.

## Connection pools

Each example sets a small pool size — two in Python, four in Go, three in
Drizzle. This is not caution for its own sake. Small hosted instances hand out a
limited number of backends, and the default pool size in most libraries assumes
a database you provisioned yourself. Two processes with default pools will lock
each other out, and the error you get (`too many connections for role`) does not
say which process is at fault.

Check the ceiling on your own instance before raising these numbers:

```sql
SELECT current_setting('max_connections')::int AS ceiling,
       count(*)                                AS in_use
FROM pg_stat_activity;
```

## Cleaning up

```sql
DROP TABLE IF EXISTS reading_sessions, books, shelves CASCADE;
```
