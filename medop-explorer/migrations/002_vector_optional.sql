BEGIN;
SET search_path = medop, public;

-- Try to enable pgvector only if available; never hard-fail this migration.
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_available_extensions WHERE name = 'vector') THEN
    CREATE EXTENSION IF NOT EXISTS vector;
  ELSE
    RAISE NOTICE 'pgvector extension is not available on this server. Vector features remain disabled.';
  END IF;
END $$;

-- Only add embedding column + index if vector type exists.
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_type WHERE typname = 'vector') THEN
    ALTER TABLE medop.problem_cluster
      ADD COLUMN IF NOT EXISTS embedding vector(768);

    -- ivfflat index (cosine distance)
    CREATE INDEX IF NOT EXISTS cluster_embedding_ivfflat
      ON medop.problem_cluster USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);
  ELSE
    RAISE NOTICE 'vector type not present (extension not installed). Skipping embedding column creation.';
  END IF;
END $$;

COMMIT;
