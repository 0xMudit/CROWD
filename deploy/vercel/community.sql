BEGIN;
SET LOCAL lock_timeout='3s';
SET LOCAL search_path TO crowd_practice;
CREATE TABLE IF NOT EXISTS product_photos (
 id uuid PRIMARY KEY, auction_id uuid NOT NULL REFERENCES auctions(id) ON DELETE CASCADE,
 content bytea NOT NULL CHECK(octet_length(content) BETWEEN 1 AND 230000),
 added timestamptz NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS photos_auction ON product_photos(auction_id);
CREATE TABLE IF NOT EXISTS conversations (
 id uuid PRIMARY KEY, auction_id uuid NOT NULL REFERENCES auctions(id) ON DELETE CASCADE,
 buyer uuid NOT NULL REFERENCES users(id),seller uuid NOT NULL REFERENCES users(id),
 touched timestamptz NOT NULL DEFAULT now(), UNIQUE (auction_id,buyer),CHECK (buyer<>seller));
CREATE INDEX IF NOT EXISTS inbox_buyer ON conversations(buyer,touched DESC);
CREATE INDEX IF NOT EXISTS inbox_seller ON conversations(seller,touched DESC);
CREATE TABLE IF NOT EXISTS conversation_messages (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 conversation uuid NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
 author uuid NOT NULL REFERENCES users(id), body varchar(1000) NOT NULL,
 sent timestamptz NOT NULL DEFAULT clock_timestamp(), seen boolean NOT NULL DEFAULT false,
 request_id uuid NOT NULL, UNIQUE(conversation,author,request_id));
CREATE INDEX IF NOT EXISTS thread_history ON conversation_messages(conversation,id DESC);
CREATE INDEX IF NOT EXISTS sender_daily ON conversation_messages(author,sent DESC);
CREATE TABLE IF NOT EXISTS chat_blocks (
 owner_id uuid NOT NULL REFERENCES users(id),other_id uuid NOT NULL REFERENCES users(id),PRIMARY KEY(owner_id,other_id));
CREATE TABLE IF NOT EXISTS community_reports(
 reporter uuid NOT NULL REFERENCES users(id),auction_id uuid NOT NULL REFERENCES auctions(id),
 target uuid NOT NULL REFERENCES users(id),reason varchar(240) NOT NULL,reported timestamptz DEFAULT now(),
 PRIMARY KEY(reporter,auction_id,target));
REVOKE ALL ON product_photos,conversations,conversation_messages,chat_blocks,community_reports FROM PUBLIC, anon,authenticated;
GRANT SELECT,INSERT ON product_photos,community_reports TO crowd_runtime;
GRANT SELECT,INSERT,UPDATE ON conversations,conversation_messages TO crowd_runtime;
GRANT SELECT,INSERT,DELETE ON chat_blocks TO crowd_runtime;
COMMIT;
