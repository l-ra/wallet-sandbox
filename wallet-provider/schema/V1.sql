-- V1
CREATE TABLE IF NOT EXISTS challenges (id BIGSERIAL PRIMARY KEY, "value" bytea NOT NULL, created_at TIMESTAMP NOT NULL, expires_at TIMESTAMP NOT NULL, unused BOOLEAN NOT NULL);
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1
    FROM pg_constraint
    WHERE conname = 'challenges_value_unique_idx'
      AND conrelid = 'challenges'::regclass
  ) THEN
    ALTER TABLE challenges ADD CONSTRAINT challenges_value_unique_idx UNIQUE ("value");
  END IF;
END $$;
CREATE SEQUENCE IF NOT EXISTS challenges_id_seq START WITH 1 MINVALUE 1 MAXVALUE 9223372036854775807;
