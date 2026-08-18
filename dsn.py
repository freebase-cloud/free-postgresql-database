#!/usr/bin/env python3
# freebase.cloud — free cloud databases, MCP-ready: https://freebase.cloud
"""Turn one Postgres connection string into the config every client wants.

You are handed a DSN. Five minutes later you are still translating it into a
Prisma `.env` line, a SQLAlchemy URL with the right driver prefix, a Go
`pgx.ParseConfig` string and a Drizzle config object. This does that.

    export FREEBASE_DSN='postgresql://user:pw@host:5432/appdb?sslmode=require'
    python3 dsn.py
    python3 dsn.py --only prisma
    python3 dsn.py --redact          # safe to paste into an issue

Standard library only. Nothing is sent anywhere; the DSN is parsed locally.
"""

from __future__ import annotations

import argparse
import os
import sys
import urllib.parse as up

TARGETS = ("psql", "prisma", "sqlalchemy", "pgx", "drizzle", "env")


class Dsn:
    def __init__(self, raw: str):
        parsed = up.urlparse(raw)
        if parsed.scheme not in ("postgres", "postgresql"):
            raise ValueError(
                f"expected a postgres:// or postgresql:// URI, got {parsed.scheme!r}"
            )
        self.raw = raw
        self.user = up.unquote(parsed.username or "")
        self.password = up.unquote(parsed.password or "")
        self.host = parsed.hostname or ""
        self.port = parsed.port or 5432
        self.database = parsed.path.lstrip("/") or ""
        self.params = dict(up.parse_qsl(parsed.query))
        self.mask = False  # set by --redact; honoured by every rebuild()
        if not self.host:
            raise ValueError("no host in connection string")
        if not self.database:
            raise ValueError("no database name in connection string")

    @property
    def sslmode(self) -> str:
        return self.params.get("sslmode", "prefer")

    def rebuild(self, scheme: str = "postgresql") -> str:
        auth = up.quote(self.user, safe="")
        if self.password:
            auth += ":" + ("********" if self.mask else up.quote(self.password, safe=""))
        query = "?" + up.urlencode(self.params) if self.params else ""
        return f"{scheme}://{auth}@{self.host}:{self.port}/{self.database}{query}"


def block(title: str, body: str) -> str:
    bar = "-" * len(title)
    return f"{title}\n{bar}\n{body.rstrip()}\n"


def emit_psql(d: Dsn, uri: str) -> str:
    return block(
        "psql",
        f"""
psql "{uri}"

# or with discrete flags, which is easier to eyeball:
psql -h {d.host} -p {d.port} -U {d.user} -d {d.database}
# password from the PGPASSWORD env var or ~/.pgpass
""",
    )


def emit_prisma(d: Dsn, uri: str) -> str:
    return block(
        "Prisma",
        f"""
# .env
DATABASE_URL="{uri}"

// schema.prisma
datasource db {{
  provider = "postgresql"
  url      = env("DATABASE_URL")
}}
""",
    )


def emit_sqlalchemy(d: Dsn, uri: str) -> str:
    psyco = d.rebuild("postgresql+psycopg")
    asyncpg = d.rebuild("postgresql+asyncpg")
    return block(
        "SQLAlchemy",
        f"""
# psycopg 3 (sync)
engine = create_engine("{psyco}")

# asyncpg (async) — note: asyncpg rejects sslmode in the query string,
# pass ssl=True through connect_args instead
engine = create_async_engine(
    "{asyncpg.split('?')[0]}",
    connect_args={{"ssl": {"True" if d.sslmode not in ("disable", "allow") else "False"}}},
)
""",
    )


def emit_pgx(d: Dsn, uri: str) -> str:
    return block(
        "pgx (Go)",
        f"""
// pgx accepts the URI unchanged
pool, err := pgxpool.New(ctx, os.Getenv("FREEBASE_DSN"))

// keyword/value form, if you prefer it
const conn = "host={d.host} port={d.port} user={d.user} " +
             "dbname={d.database} sslmode={d.sslmode}"
""",
    )


def emit_drizzle(d: Dsn, uri: str) -> str:
    return block(
        "Drizzle",
        f"""
// drizzle.config.ts
export default {{
  schema: "./src/schema.ts",
  out: "./drizzle",
  dialect: "postgresql",
  dbCredentials: {{ url: process.env.FREEBASE_DSN! }},
}};

// runtime
const client = postgres(process.env.FREEBASE_DSN!, {{ max: 4 }});
export const db = drizzle(client);
""",
    )


def emit_env(d: Dsn, uri: str) -> str:
    return block(
        "Discrete environment variables",
        f"""
PGHOST={d.host}
PGPORT={d.port}
PGUSER={d.user}
PGDATABASE={d.database}
PGSSLMODE={d.sslmode}
# PGPASSWORD is deliberately not printed
""",
    )


EMITTERS = {
    "psql": emit_psql,
    "prisma": emit_prisma,
    "sqlalchemy": emit_sqlalchemy,
    "pgx": emit_pgx,
    "drizzle": emit_drizzle,
    "env": emit_env,
}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("dsn", nargs="?", help="connection string; defaults to $FREEBASE_DSN")
    ap.add_argument("--only", choices=TARGETS, action="append",
                    help="emit just this target (repeatable)")
    ap.add_argument("--redact", action="store_true",
                    help="replace the password with asterisks in all output")
    args = ap.parse_args()

    raw = args.dsn or os.environ.get("FREEBASE_DSN") or os.environ.get("DATABASE_URL")
    if not raw:
        print("No DSN. Set FREEBASE_DSN or pass one as an argument.", file=sys.stderr)
        return 1

    try:
        dsn = Dsn(raw)
    except ValueError as exc:
        print(f"Could not parse the connection string: {exc}", file=sys.stderr)
        return 1

    dsn.mask = args.redact
    uri = dsn.rebuild()

    print()
    print(f"host      {dsn.host}")
    print(f"port      {dsn.port}")
    print(f"database  {dsn.database}")
    print(f"user      {dsn.user}")
    print(f"password  {'set' if dsn.password else 'NOT SET — expect a prompt'}")
    print(f"sslmode   {dsn.sslmode}")
    if dsn.sslmode in ("disable", "allow"):
        print("          warning: traffic to a hosted database should use "
              "sslmode=require or stricter")
    print()

    for name in (args.only or TARGETS):
        print(EMITTERS[name](dsn, uri))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
