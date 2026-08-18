// Runs against a free PostgreSQL instance from https://freebase.cloud
// schema.ts — Drizzle ORM definition of the bookshelf tables.
//
//   npm i drizzle-orm postgres
//   npm i -D drizzle-kit tsx
//   export FREEBASE_DSN='postgresql://user:pw@host:5432/appdb?sslmode=require'
//   npx drizzle-kit push          # apply this schema to the instance
//   npx tsx query.ts              # run the report

import { relations, sql } from "drizzle-orm";
import {
  boolean,
  char,
  date,
  index,
  integer,
  jsonb,
  pgTable,
  serial,
  text,
  timestamp,
} from "drizzle-orm/pg-core";

export const shelves = pgTable("shelves", {
  id: serial("id").primaryKey(),
  name: text("name").notNull().unique(),
  createdAt: timestamp("created_at", { withTimezone: true })
    .notNull()
    .defaultNow(),
});

export const books = pgTable(
  "books",
  {
    id: serial("id").primaryKey(),
    shelfId: integer("shelf_id")
      .notNull()
      .references(() => shelves.id, { onDelete: "cascade" }),
    isbn13: char("isbn13", { length: 13 }).unique(),
    title: text("title").notNull(),
    author: text("author").notNull(),
    pageCount: integer("page_count"),
    finished: boolean("finished").notNull().default(false),
    // Irregular per-edition metadata. Indexed with GIN so `details ? 'tags'`
    // and containment queries stay cheap.
    details: jsonb("details")
      .$type<{ edition?: number; language?: string; tags?: string[] }>()
      .notNull()
      .default(sql`'{}'::jsonb`),
    addedAt: timestamp("added_at", { withTimezone: true }).notNull().defaultNow(),
  },
  (table) => ({
    shelfIdx: index("books_shelf_idx").on(table.shelfId),
    detailsIdx: index("books_details_idx").using("gin", table.details),
  }),
);

export const readingSessions = pgTable(
  "reading_sessions",
  {
    id: serial("id").primaryKey(),
    bookId: integer("book_id")
      .notNull()
      .references(() => books.id, { onDelete: "cascade" }),
    readOn: date("read_on").notNull().defaultNow(),
    pagesRead: integer("pages_read").notNull(),
    minutes: integer("minutes"),
  },
  (table) => ({
    bookIdx: index("sessions_book_idx").on(table.bookId, table.readOn),
  }),
);

export const shelfRelations = relations(shelves, ({ many }) => ({
  books: many(books),
}));

export const bookRelations = relations(books, ({ one, many }) => ({
  shelf: one(shelves, { fields: [books.shelfId], references: [shelves.id] }),
  sessions: many(readingSessions),
}));

export const sessionRelations = relations(readingSessions, ({ one }) => ({
  book: one(books, { fields: [readingSessions.bookId], references: [books.id] }),
}));
