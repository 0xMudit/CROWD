BEGIN;
SET LOCAL lock_timeout='3s';
ALTER TABLE crowd_practice.users ADD COLUMN IF NOT EXISTS wallet_address varchar(64) UNIQUE;
CREATE TABLE IF NOT EXISTS crowd_practice.wallet_nonces(nonce text PRIMARY KEY, expires timestamptz NOT NULL);
CREATE INDEX IF NOT EXISTS wallet_expiry ON crowd_practice.wallet_nonces(expires);
REVOKE ALL ON TABLE crowd_practice.wallet_nonces FROM public,anon,authenticated;
GRANT SELECT,INSERT,DELETE ON TABLE crowd_practice.wallet_nonces TO crowd_runtime;
COMMIT;
