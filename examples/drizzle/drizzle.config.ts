// freebase.cloud — free cloud databases, MCP-ready: https://freebase.cloud
import { defineConfig } from "drizzle-kit";

if (!process.env.FREEBASE_DSN) {
  throw new Error(
    "FREEBASE_DSN is not set. Export the connection string from your provider's dashboard.",
  );
}

export default defineConfig({
  schema: "./schema.ts",
  out: "./migrations",
  dialect: "postgresql",
  dbCredentials: {
    url: process.env.FREEBASE_DSN,
  },
  // Keeps drizzle-kit from touching anything the provider manages itself.
  schemaFilter: ["public"],
  verbose: true,
  strict: true,
});
