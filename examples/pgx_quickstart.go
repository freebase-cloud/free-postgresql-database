// freebase.cloud — free cloud databases, MCP-ready: https://freebase.cloud
// pgx_quickstart.go — the same bookshelf, from Go.
//
//	go mod init bookshelf
//	go get github.com/jackc/pgx/v5
//	export FREEBASE_DSN='postgresql://user:pw@host:5432/appdb?sslmode=require'
//	go run pgx_quickstart.go
//	go run pgx_quickstart.go -log "Eloquent" -pages 30
//
// pgx takes the connection URI unchanged — no rewriting, no driver prefix.
// Run bookshelf.sql first if you want the seed data; this file only needs the
// tables to exist and will create them if they do not.
package main

import (
	"context"
	"flag"
	"fmt"
	"log"
	"os"
	"strings"
	"text/tabwriter"
	"time"

	"github.com/jackc/pgx/v5/pgxpool"
)

const ddl = `
CREATE TABLE IF NOT EXISTS shelves (
    id         integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name       text NOT NULL UNIQUE,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS books (
    id         integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    shelf_id   integer NOT NULL REFERENCES shelves(id) ON DELETE CASCADE,
    isbn13     char(13) UNIQUE,
    title      text NOT NULL,
    author     text NOT NULL,
    page_count integer CHECK (page_count > 0),
    finished   boolean NOT NULL DEFAULT false,
    details    jsonb NOT NULL DEFAULT '{}'::jsonb,
    added_at   timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS reading_sessions (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    book_id    integer NOT NULL REFERENCES books(id) ON DELETE CASCADE,
    read_on    date NOT NULL DEFAULT current_date,
    pages_read integer NOT NULL CHECK (pages_read > 0),
    minutes    integer
);`

type progress struct {
	Title     string
	PageCount int
	PagesRead int
	LastRead  *time.Time
}

func main() {
	titleFlag := flag.String("log", "", "log a reading session against the book whose title contains this")
	pagesFlag := flag.Int("pages", 20, "pages read in that session")
	flag.Parse()

	dsn := os.Getenv("FREEBASE_DSN")
	if dsn == "" {
		log.Fatal("FREEBASE_DSN is not set")
	}

	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()

	cfg, err := pgxpool.ParseConfig(dsn)
	if err != nil {
		log.Fatalf("bad DSN: %v", err)
	}
	// Free tiers are stingy with connections. Four is plenty for one process
	// and leaves room for psql in another terminal.
	cfg.MaxConns = 4
	cfg.MaxConnIdleTime = time.Minute

	pool, err := pgxpool.NewWithConfig(ctx, cfg)
	if err != nil {
		log.Fatalf("connect: %v", err)
	}
	defer pool.Close()

	var version string
	if err := pool.QueryRow(ctx, "SELECT version()").Scan(&version); err != nil {
		log.Fatalf("handshake: %v", err)
	}
	fmt.Printf("connected: %s\n\n", strings.SplitN(version, " on ", 2)[0])

	if _, err := pool.Exec(ctx, ddl); err != nil {
		log.Fatalf("ddl: %v", err)
	}
	if err := seed(ctx, pool); err != nil {
		log.Fatalf("seed: %v", err)
	}

	if *titleFlag != "" {
		if err := logSession(ctx, pool, *titleFlag, *pagesFlag); err != nil {
			log.Fatalf("log: %v", err)
		}
	}

	rows, err := report(ctx, pool)
	if err != nil {
		log.Fatalf("report: %v", err)
	}
	render(rows)
}

func seed(ctx context.Context, pool *pgxpool.Pool) error {
	batch := `
INSERT INTO shelves (name) VALUES ('to-read'), ('reading'), ('finished')
ON CONFLICT (name) DO NOTHING;

INSERT INTO books (shelf_id, isbn13, title, author, page_count, details)
SELECT s.id, v.isbn, v.title, v.author, v.pages, v.details::jsonb
FROM (VALUES
    ('reading', '9781593279509', 'Eloquent JavaScript', 'Marijn Haverbeke', 472, '{"edition":3}'),
    ('reading', '9780262033848', 'Introduction to Algorithms', 'Cormen et al.', 1292, '{"edition":3}'),
    ('to-read', '9781449373320', 'Designing Data-Intensive Applications', 'Martin Kleppmann', 616, '{"tags":["databases"]}')
) AS v(shelf, isbn, title, author, pages, details)
JOIN shelves s ON s.name = v.shelf
ON CONFLICT (isbn13) DO NOTHING;`
	_, err := pool.Exec(ctx, batch)
	return err
}

func logSession(ctx context.Context, pool *pgxpool.Pool, title string, pages int) error {
	tx, err := pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(ctx)

	var id int
	var found string
	err = tx.QueryRow(ctx,
		`SELECT id, title FROM books WHERE title ILIKE '%' || $1 || '%' LIMIT 1`,
		title).Scan(&id, &found)
	if err != nil {
		return fmt.Errorf("no book matching %q: %w", title, err)
	}

	if _, err := tx.Exec(ctx,
		`INSERT INTO reading_sessions (book_id, pages_read) VALUES ($1, $2)`,
		id, pages); err != nil {
		return err
	}
	if err := tx.Commit(ctx); err != nil {
		return err
	}
	fmt.Printf("logged %d pages of %q\n\n", pages, found)
	return nil
}

func report(ctx context.Context, pool *pgxpool.Pool) ([]progress, error) {
	const q = `
SELECT b.title,
       b.page_count,
       COALESCE(SUM(r.pages_read), 0)::int AS pages_read,
       MAX(r.read_on)                      AS last_read
FROM books b
LEFT JOIN reading_sessions r ON r.book_id = b.id
GROUP BY b.id
ORDER BY pages_read DESC, b.title`

	rows, err := pool.Query(ctx, q)
	if err != nil {
		return nil, err
	}
	defer rows.Close()

	var out []progress
	for rows.Next() {
		var p progress
		if err := rows.Scan(&p.Title, &p.PageCount, &p.PagesRead, &p.LastRead); err != nil {
			return nil, err
		}
		out = append(out, p)
	}
	return out, rows.Err()
}

func render(rows []progress) {
	w := tabwriter.NewWriter(os.Stdout, 0, 4, 2, ' ', 0)
	fmt.Fprintln(w, "TITLE\tREAD\tTOTAL\tPCT\tLAST")
	for _, p := range rows {
		pct := 0.0
		if p.PageCount > 0 {
			pct = 100 * float64(p.PagesRead) / float64(p.PageCount)
		}
		last := "never"
		if p.LastRead != nil {
			last = p.LastRead.Format("2006-01-02")
		}
		fmt.Fprintf(w, "%s\t%d\t%d\t%.0f%%\t%s\n", p.Title, p.PagesRead, p.PageCount, pct, last)
	}
	w.Flush()
}
