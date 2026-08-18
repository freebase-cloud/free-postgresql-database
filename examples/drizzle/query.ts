// Part of the freebase.cloud examples — https://freebase.cloud
// query.ts — read the bookshelf back through Drizzle.
//
//   npx tsx query.ts
//
// Uses the `postgres` driver rather than node-postgres because its connection
// limit is a single number, which matters when the instance only offers a
// handful of slots.

import { desc, eq, sql } from "drizzle-orm";
import { drizzle } from "drizzle-orm/postgres-js";
import postgres from "postgres";

import { books, readingSessions, shelves } from "./schema";

const dsn = process.env.FREEBASE_DSN;
if (!dsn) {
  console.error("FREEBASE_DSN is not set.");
  process.exit(1);
}

// max: 3 — deliberately low. Serverless runtimes that open a pool per
// invocation are the usual way a small instance runs out of connections.
const client = postgres(dsn, { max: 3, idle_timeout: 20 });
const db = drizzle(client, { schema: { shelves, books, readingSessions } });

async function main() {
  const [{ version }] = await client<{ version: string }[]>`SELECT version()`;
  console.log(`connected: ${version.split(" on ")[0]}\n`);

  const pagesRead = sql<number>`coalesce(sum(${readingSessions.pagesRead}), 0)::int`;

  const progress = await db
    .select({
      title: books.title,
      author: books.author,
      pageCount: books.pageCount,
      pagesRead,
      lastRead: sql<string | null>`max(${readingSessions.readOn})`,
    })
    .from(books)
    .leftJoin(readingSessions, eq(readingSessions.bookId, books.id))
    .groupBy(books.id)
    .orderBy(desc(pagesRead));

  console.table(
    progress.map((row) => ({
      title: row.title,
      read: row.pagesRead,
      total: row.pageCount ?? 0,
      pct: row.pageCount
        ? `${Math.round((100 * row.pagesRead) / row.pageCount)}%`
        : "-",
      last: row.lastRead ?? "never",
    })),
  );

  // JSONB containment, straight through to the GIN index defined in schema.ts.
  const tagged = await db
    .select({ title: books.title, details: books.details })
    .from(books)
    .where(sql`${books.details} ? 'tags'`);

  if (tagged.length) {
    console.log("\ntagged books:");
    for (const row of tagged) {
      console.log(`  ${row.title} → ${row.details.tags?.join(", ")}`);
    }
  }

  await client.end();
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
