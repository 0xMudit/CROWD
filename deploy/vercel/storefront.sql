BEGIN;
SET LOCAL lock_timeout='3s';
SET LOCAL search_path TO crowd_practice;
CREATE TABLE IF NOT EXISTS seller_follows (
 follower_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 seller_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 created_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(follower_id,seller_id), CHECK(follower_id<>seller_id)
);
CREATE INDEX IF NOT EXISTS follows_seller_idx ON seller_follows(seller_id);
ALTER TABLE conversations ALTER COLUMN auction_id DROP NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS direct_chat_idx ON conversations(buyer,seller) WHERE auction_id IS NULL;
CREATE TABLE IF NOT EXISTS direct_chat_reports(
 reporter uuid NOT NULL REFERENCES users(id), conversation_id uuid NOT NULL REFERENCES conversations(id),
 reason varchar(240) NOT NULL, reported timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(reporter,conversation_id)
);
REVOKE ALL ON seller_follows,direct_chat_reports FROM PUBLIC,anon,authenticated;
GRANT SELECT,INSERT,DELETE ON seller_follows TO crowd_runtime;
GRANT SELECT,INSERT ON direct_chat_reports TO crowd_runtime;
COMMIT;
