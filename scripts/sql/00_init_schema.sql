CREATE SCHEMA IF NOT EXISTS dardoc_ops;

SET search_path TO dardoc_ops;

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

DO $$
BEGIN
    RAISE NOTICE 'Schema dardoc_ops initialized successfully.';
END $$;
