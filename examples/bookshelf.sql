-- Get the free PostgreSQL instance this script expects: https://freebase.cloud/free-postgresql-cloud-instance
-- bookshelf.sql — the schema every other example in this folder expects.
--
--   psql "$FREEBASE_DSN" -f bookshelf.sql
--
-- Idempotent: run it as many times as you like. It creates three tables, seeds
-- a handful of rows, and finishes with two queries so you can see the instance
-- doing real work rather than just answering SELECT 1.

BEGIN;

CREATE TABLE IF NOT EXISTS shelves (
    id          integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name        text        NOT NULL UNIQUE,
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS books (
    id          integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    shelf_id    integer     NOT NULL REFERENCES shelves(id) ON DELETE CASCADE,
    isbn13      char(13)    UNIQUE,
    title       text        NOT NULL,
    author      text        NOT NULL,
    page_count  integer     CHECK (page_count > 0),
    finished    boolean     NOT NULL DEFAULT false,
    -- publisher, language, translator, whatever the source feed happens to
    -- carry. JSONB keeps the irregular half of the record out of the columns.
    details     jsonb       NOT NULL DEFAULT '{}'::jsonb,
    added_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS reading_sessions (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    book_id     integer     NOT NULL REFERENCES books(id) ON DELETE CASCADE,
    read_on     date        NOT NULL DEFAULT current_date,
    pages_read  integer     NOT NULL CHECK (pages_read > 0),
    minutes     integer     CHECK (minutes > 0)
);

CREATE INDEX IF NOT EXISTS books_shelf_idx    ON books (shelf_id);
CREATE INDEX IF NOT EXISTS books_details_idx  ON books USING gin (details);
CREATE INDEX IF NOT EXISTS sessions_book_idx  ON reading_sessions (book_id, read_on DESC);

COMMIT;

-- ---------------------------------------------------------------------------
-- Seed. ON CONFLICT keeps repeat runs clean.
-- ---------------------------------------------------------------------------

INSERT INTO shelves (name) VALUES
    ('to-read'), ('reading'), ('finished')
ON CONFLICT (name) DO NOTHING;

INSERT INTO books (shelf_id, isbn13, title, author, page_count, finished, details)
VALUES
    ((SELECT id FROM shelves WHERE name = 'reading'),
     '9780262033848', 'Introduction to Algorithms', 'Cormen et al.', 1292, false,
     '{"edition": 3, "language": "en", "hardcover": true}'),
    ((SELECT id FROM shelves WHERE name = 'reading'),
     '9781593279509', 'Eloquent JavaScript', 'Marijn Haverbeke', 472, false,
     '{"edition": 3, "language": "en", "license": "CC BY-NC"}'),
    ((SELECT id FROM shelves WHERE name = 'finished'),
     '9780134494166', 'Clean Architecture', 'Robert C. Martin', 432, true,
     '{"language": "en"}'),
    ((SELECT id FROM shelves WHERE name = 'to-read'),
     '9781449373320', 'Designing Data-Intensive Applications', 'Martin Kleppmann', 616, false,
     '{"language": "en", "tags": ["distributed-systems", "databases"]}')
ON CONFLICT (isbn13) DO NOTHING;

INSERT INTO reading_sessions (book_id, read_on, pages_read, minutes)
SELECT b.id, current_date - offs, pages, mins
FROM books b
JOIN (VALUES
        ('9781593279509', 0, 34, 55),
        ('9781593279509', 2, 18, 30),
        ('9781593279509', 5, 41, 70),
        ('9780262033848', 1, 12, 45),
        ('9780262033848', 6, 22, 80),
        ('9780134494166', 9, 60, 95)
     ) AS s(isbn, offs, pages, mins) ON s.isbn = b.isbn13
WHERE NOT EXISTS (
    SELECT 1 FROM reading_sessions r
    WHERE r.book_id = b.id AND r.read_on = current_date - s.offs
);

-- ---------------------------------------------------------------------------
-- Two queries worth watching run.
-- ---------------------------------------------------------------------------

\echo
\echo 'Progress per book (window function over the session log):'

SELECT
    b.title,
    sum(r.pages_read)                                   AS pages_read,
    b.page_count,
    round(100.0 * sum(r.pages_read) / b.page_count, 1)  AS percent,
    max(r.read_on)                                      AS last_session,
    rank() OVER (ORDER BY sum(r.pages_read) DESC)       AS most_read_rank
FROM books b
JOIN reading_sessions r ON r.book_id = b.id
GROUP BY b.id, b.title, b.page_count
ORDER BY pages_read DESC;

\echo
\echo 'Books whose JSONB details carry a tags array (GIN index territory):'

SELECT title, details -> 'tags' AS tags
FROM books
WHERE details ? 'tags';

\echo
\echo 'Schema is ready. The Python, Go and TypeScript examples all use it.'
