BEGIN;
CREATE SCHEMA crowd_practice;
REVOKE ALL ON SCHEMA crowd_practice FROM PUBLIC,anon,authenticated;
SET LOCAL search_path TO crowd_practice;
CREATE ROLE crowd_runtime LOGIN PASSWORD '__PASSWORD__' NOINHERIT NOCREATEDB NOCREATEROLE CONNECTION LIMIT 12;
GRANT USAGE ON SCHEMA crowd_practice TO crowd_runtime;
CREATE TYPE auctionstatus AS ENUM ('DRAFT', 'ACTIVE', 'ENDED', 'CANCELLED');
CREATE TYPE orderstatus AS ENUM ('AWAITING_PAYMENT', 'PAID', 'SHIPPED', 'DELIVERED', 'CANCELLED', 'REFUNDED');
CREATE TABLE users (
	id UUID NOT NULL,
	email VARCHAR(254) NOT NULL,
	password_hash VARCHAR(255) NOT NULL,
	display_name VARCHAR(80) NOT NULL,
	phone_e164 VARCHAR(16),
	city VARCHAR(80),
	pincode VARCHAR(6),
	is_active BOOLEAN NOT NULL,
	is_seller_verified BOOLEAN NOT NULL,
	is_moderator BOOLEAN DEFAULT 'false' NOT NULL,
	email_verified_at TIMESTAMP WITH TIME ZONE,
	phone_verified_at TIMESTAMP WITH TIME ZONE,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (phone_e164)
);
CREATE UNIQUE INDEX ix_users_email ON users (email);
CREATE TABLE kyc_provider_events (
	event_id VARCHAR(128) NOT NULL,
	provider_session_id VARCHAR(128) NOT NULL,
	received_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (event_id)
);
CREATE INDEX ix_kyc_provider_events_provider_session_id ON kyc_provider_events (provider_session_id);
CREATE TABLE worker_heartbeats (
	worker_name VARCHAR(64) NOT NULL,
	last_tick_at TIMESTAMP WITH TIME ZONE NOT NULL,
	last_success_at TIMESTAMP WITH TIME ZONE,
	processed_count INTEGER NOT NULL,
	consecutive_failures INTEGER NOT NULL,
	last_error_code VARCHAR(48),
	PRIMARY KEY (worker_name)
);
CREATE TABLE outbox_events (
	id UUID NOT NULL,
	topic VARCHAR(120) NOT NULL,
	aggregate_id UUID NOT NULL,
	payload JSON NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	published_at TIMESTAMP WITH TIME ZONE,
	attempt_count INTEGER DEFAULT '0' NOT NULL,
	next_attempt_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	lease_token UUID,
	lease_until TIMESTAMP WITH TIME ZONE,
	last_error_code VARCHAR(48),
	dead_lettered_at TIMESTAMP WITH TIME ZONE,
	queue_message_id VARCHAR(120),
	PRIMARY KEY (id),
	CONSTRAINT ck_outbox_attempt_count_nonnegative CHECK (attempt_count >= 0)
);
CREATE INDEX ix_outbox_events_aggregate_id ON outbox_events (aggregate_id);
CREATE INDEX ix_outbox_pending_schedule ON outbox_events (published_at, dead_lettered_at, next_attempt_at, created_at);
CREATE INDEX ix_outbox_events_topic ON outbox_events (topic);
CREATE INDEX ix_outbox_events_next_attempt_at ON outbox_events (next_attempt_at);
CREATE TABLE request_buckets (
	key VARCHAR(64) NOT NULL,
	"window" INTEGER NOT NULL,
	hits INTEGER NOT NULL,
	PRIMARY KEY (key)
);
CREATE INDEX ix_request_buckets_window ON request_buckets ("window");
CREATE TABLE verification_challenges (
	id UUID NOT NULL,
	flow_id UUID NOT NULL,
	user_id UUID NOT NULL,
	channel VARCHAR(8) NOT NULL,
	contact_hash VARCHAR(64) NOT NULL,
	requester_hash VARCHAR(64) NOT NULL,
	code_digest VARCHAR(64) NOT NULL,
	attempts INTEGER NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
	consumed_at TIMESTAMP WITH TIME ZONE,
	PRIMARY KEY (id),
	CONSTRAINT ck_verification_channel CHECK (channel IN ('email', 'phone')),
	CONSTRAINT ck_verification_attempts CHECK (attempts >= 0 AND attempts <= 5),
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE INDEX ix_verification_requester_created ON verification_challenges (requester_hash, created_at);
CREATE INDEX ix_verification_challenges_flow_id ON verification_challenges (flow_id);
CREATE INDEX ix_verification_challenges_created_at ON verification_challenges (created_at);
CREATE INDEX ix_verification_contact_created ON verification_challenges (contact_hash, created_at);
CREATE INDEX ix_verification_challenges_user_id ON verification_challenges (user_id);
CREATE INDEX ix_verification_flow_channel ON verification_challenges (flow_id, channel);
CREATE TABLE seller_verifications (
	id UUID NOT NULL,
	user_id UUID NOT NULL,
	provider VARCHAR(40) NOT NULL,
	provider_session_id VARCHAR(128),
	status VARCHAR(24) NOT NULL,
	reason_code VARCHAR(64),
	retry_count INTEGER NOT NULL,
	requested_at TIMESTAMP WITH TIME ZONE,
	expires_at TIMESTAMP WITH TIME ZONE,
	verified_at TIMESTAMP WITH TIME ZONE,
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT ck_seller_verification_status CHECK (status IN ('not_started', 'pending', 'verified', 'rejected', 'expired', 'provider_timeout', 'manual_review')),
	CONSTRAINT ck_seller_verification_retries CHECK (retry_count >= 0 AND retry_count <= 3),
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE UNIQUE INDEX ix_seller_verifications_provider_session_id ON seller_verifications (provider_session_id);
CREATE INDEX ix_seller_verifications_status ON seller_verifications (status);
CREATE UNIQUE INDEX ix_seller_verifications_user_id ON seller_verifications (user_id);
CREATE TABLE auctions (
	id UUID NOT NULL,
	seller_id UUID NOT NULL,
	title VARCHAR(140) NOT NULL,
	description TEXT NOT NULL,
	category VARCHAR(40) NOT NULL,
	condition VARCHAR(24) NOT NULL,
	image_urls JSON NOT NULL,
	city VARCHAR(80) NOT NULL,
	pincode VARCHAR(6) NOT NULL,
	starting_price_paise INTEGER NOT NULL,
	shipping_paise INTEGER DEFAULT '0' NOT NULL,
	reserve_price_paise INTEGER,
	current_bid_paise INTEGER,
	leading_bidder_id UUID,
	status auctionstatus NOT NULL,
	start_at TIMESTAMP WITH TIME ZONE NOT NULL,
	end_at TIMESTAMP WITH TIME ZONE NOT NULL,
	visibility VARCHAR(16) DEFAULT 'visible' NOT NULL,
	extension_count INTEGER NOT NULL,
	max_extensions INTEGER NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT ck_auction_start_positive CHECK (starting_price_paise > 0),
	CONSTRAINT ck_auction_shipping_nonnegative CHECK (shipping_paise >= 0 AND shipping_paise <= 10000000),
	CONSTRAINT ck_auction_reserve CHECK (reserve_price_paise IS NULL OR reserve_price_paise >= starting_price_paise),
	CONSTRAINT ck_auction_dates CHECK (end_at > start_at),
	CONSTRAINT ck_auction_current_bid_positive CHECK (current_bid_paise IS NULL OR current_bid_paise > 0),
	CONSTRAINT ck_auction_extension_bounds CHECK (extension_count >= 0 AND max_extensions >= extension_count),
	FOREIGN KEY(seller_id) REFERENCES users (id) ON DELETE RESTRICT,
	FOREIGN KEY(leading_bidder_id) REFERENCES users (id) ON DELETE RESTRICT
);
CREATE INDEX ix_auctions_status ON auctions (status);
CREATE INDEX ix_auctions_category ON auctions (category);
CREATE INDEX ix_auction_active_ends ON auctions (status, end_at);
CREATE INDEX ix_auctions_seller_id ON auctions (seller_id);
CREATE INDEX ix_auctions_city ON auctions (city);
CREATE TABLE idempotency_records (
	id UUID NOT NULL,
	actor_id UUID NOT NULL,
	operation VARCHAR(80) NOT NULL,
	key VARCHAR(128) NOT NULL,
	request_hash VARCHAR(64) NOT NULL,
	response_body JSON,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT uq_idempotency_actor_op_key UNIQUE (actor_id, operation, key),
	FOREIGN KEY(actor_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE TABLE notification_preferences (
	user_id UUID NOT NULL,
	category VARCHAR(24) NOT NULL,
	email_enabled BOOLEAN DEFAULT 'false' NOT NULL,
	push_enabled BOOLEAN DEFAULT 'false' NOT NULL,
	in_app_enabled BOOLEAN DEFAULT 'true' NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	PRIMARY KEY (user_id, category),
	CONSTRAINT ck_notification_preference_category CHECK (category IN ('bidding', 'orders', 'shipping', 'security')),
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE TABLE notifications (
	id UUID NOT NULL,
	event_id UUID NOT NULL,
	user_id UUID NOT NULL,
	category VARCHAR(24) NOT NULL,
	title VARCHAR(120) NOT NULL,
	body VARCHAR(240) NOT NULL,
	required BOOLEAN DEFAULT 'false' NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	read_at TIMESTAMP WITH TIME ZONE,
	PRIMARY KEY (id),
	CONSTRAINT uq_notification_event_user UNIQUE (event_id, user_id),
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE INDEX ix_notifications_user_id ON notifications (user_id);
CREATE INDEX ix_notification_user_created ON notifications (user_id, created_at);
CREATE TABLE push_devices (
	id UUID NOT NULL,
	user_id UUID NOT NULL,
	device_key VARCHAR(64) NOT NULL,
	platform VARCHAR(8) NOT NULL,
	endpoint_arn VARCHAR(512) NOT NULL,
	enabled BOOLEAN DEFAULT 'true' NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT ck_push_device_platform CHECK (platform IN ('ios', 'android')),
	CONSTRAINT uq_push_device_user_key UNIQUE (user_id, device_key),
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
	UNIQUE (endpoint_arn)
);
CREATE INDEX ix_push_devices_user_id ON push_devices (user_id);
CREATE TABLE audit_logs (
	id UUID NOT NULL,
	actor_id UUID,
	action VARCHAR(120) NOT NULL,
	entity_type VARCHAR(80) NOT NULL,
	entity_id UUID NOT NULL,
	metadata_json JSON NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(actor_id) REFERENCES users (id) ON DELETE SET NULL
);
CREATE TABLE discovery_consent (
	user_id UUID NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	variant VARCHAR(12),
	served_at TIMESTAMP WITH TIME ZONE,
	opened_at TIMESTAMP WITH TIME ZONE,
	served_ids JSON,
	PRIMARY KEY (user_id),
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE TABLE bids (
	id UUID NOT NULL,
	auction_id UUID NOT NULL,
	bidder_id UUID NOT NULL,
	amount_paise INTEGER NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT ck_bid_amount_positive CHECK (amount_paise > 0),
	FOREIGN KEY(auction_id) REFERENCES auctions (id) ON DELETE RESTRICT,
	FOREIGN KEY(bidder_id) REFERENCES users (id) ON DELETE RESTRICT
);
CREATE INDEX ix_bid_auction_created ON bids (auction_id, created_at);
CREATE INDEX ix_bids_auction_id ON bids (auction_id);
CREATE INDEX ix_bids_bidder_id ON bids (bidder_id);
CREATE TABLE watchlist (
	user_id UUID NOT NULL,
	auction_id UUID NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	PRIMARY KEY (user_id, auction_id),
	CONSTRAINT uq_watchlist_user_auction UNIQUE (user_id, auction_id),
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
	FOREIGN KEY(auction_id) REFERENCES auctions (id) ON DELETE CASCADE
);
CREATE TABLE orders (
	id UUID NOT NULL,
	auction_id UUID NOT NULL,
	buyer_id UUID NOT NULL,
	seller_id UUID NOT NULL,
	total_paise INTEGER NOT NULL,
	item_price_paise INTEGER NOT NULL,
	shipping_paise INTEGER DEFAULT '0' NOT NULL,
	platform_fee_paise INTEGER DEFAULT '0' NOT NULL,
	tax_paise INTEGER DEFAULT '0' NOT NULL,
	status orderstatus NOT NULL,
	shipping_name VARCHAR(100),
	shipping_phone_e164 VARCHAR(16),
	shipping_address TEXT,
	shipping_city VARCHAR(80),
	shipping_pincode VARCHAR(6),
	payment_deadline TIMESTAMP WITH TIME ZONE NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT uq_order_auction UNIQUE (auction_id),
	CONSTRAINT ck_order_total_positive CHECK (total_paise > 0),
	CONSTRAINT ck_order_price_breakdown CHECK (item_price_paise > 0 AND shipping_paise >= 0 AND platform_fee_paise >= 0 AND tax_paise >= 0 AND total_paise = item_price_paise + shipping_paise + platform_fee_paise + tax_paise),
	FOREIGN KEY(auction_id) REFERENCES auctions (id) ON DELETE RESTRICT,
	FOREIGN KEY(buyer_id) REFERENCES users (id) ON DELETE RESTRICT,
	FOREIGN KEY(seller_id) REFERENCES users (id) ON DELETE RESTRICT
);
CREATE TABLE notification_deliveries (
	id UUID NOT NULL,
	notification_id UUID NOT NULL,
	channel VARCHAR(8) NOT NULL,
	recipient_key VARCHAR(64) NOT NULL,
	status VARCHAR(16) DEFAULT 'pending' NOT NULL,
	attempt_count INTEGER DEFAULT '0' NOT NULL,
	next_attempt_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	lease_token UUID,
	lease_until TIMESTAMP WITH TIME ZONE,
	sent_at TIMESTAMP WITH TIME ZONE,
	last_error_code VARCHAR(48),
	PRIMARY KEY (id),
	CONSTRAINT uq_notification_delivery_channel UNIQUE (notification_id, channel, recipient_key),
	CONSTRAINT ck_notification_delivery_channel CHECK (channel IN ('email', 'push')),
	CONSTRAINT ck_notification_delivery_status CHECK (status IN ('pending', 'sent', 'suppressed', 'dead_lettered')),
	CONSTRAINT ck_notification_delivery_attempts CHECK (attempt_count >= 0),
	FOREIGN KEY(notification_id) REFERENCES notifications (id) ON DELETE CASCADE
);
CREATE INDEX ix_notification_delivery_schedule ON notification_deliveries (status, next_attempt_at);
CREATE TABLE listing_cases (
	id UUID NOT NULL,
	auction_id UUID NOT NULL,
	reporter_id UUID NOT NULL,
	reviewer_id UUID,
	reason VARCHAR(40) NOT NULL,
	evidence TEXT NOT NULL,
	resolution VARCHAR(40),
	appeal TEXT,
	status VARCHAR(20) NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(auction_id) REFERENCES auctions (id),
	FOREIGN KEY(reporter_id) REFERENCES users (id),
	FOREIGN KEY(reviewer_id) REFERENCES users (id)
);
CREATE INDEX ix_listing_cases_auction_id ON listing_cases (auction_id);
CREATE INDEX ix_listing_cases_reporter_id ON listing_cases (reporter_id);
CREATE INDEX ix_listing_cases_status ON listing_cases (status);
CREATE TABLE order_shipments (
	id UUID NOT NULL,
	order_id UUID NOT NULL,
	carrier_name VARCHAR(40) NOT NULL,
	tracking_reference VARCHAR(100) NOT NULL,
	status VARCHAR(24) NOT NULL,
	event_sequence INTEGER NOT NULL,
	last_event_hash VARCHAR(64),
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT uq_order_shipment_order UNIQUE (order_id),
	CONSTRAINT ck_order_shipment_status CHECK (status IN ('shipped', 'in_transit', 'delayed', 'out_for_delivery', 'delivered', 'exception', 'lost')),
	FOREIGN KEY(order_id) REFERENCES orders (id) ON DELETE RESTRICT
);
CREATE INDEX ix_order_shipments_status ON order_shipments (status);
CREATE TABLE seller_reviews (
	id UUID NOT NULL,
	order_id UUID NOT NULL,
	seller_id UUID NOT NULL,
	buyer_id UUID NOT NULL,
	rating INTEGER NOT NULL,
	review_text VARCHAR(1000) NOT NULL,
	status VARCHAR(16) NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	moderated_at TIMESTAMP WITH TIME ZONE,
	moderator_id UUID,
	PRIMARY KEY (id),
	CONSTRAINT uq_seller_review_order UNIQUE (order_id),
	CONSTRAINT ck_seller_review_rating CHECK (rating >= 1 AND rating <= 5),
	CONSTRAINT ck_seller_review_status CHECK (status IN ('pending', 'published', 'hidden', 'rejected')),
	FOREIGN KEY(order_id) REFERENCES orders (id) ON DELETE CASCADE,
	FOREIGN KEY(seller_id) REFERENCES users (id) ON DELETE RESTRICT,
	FOREIGN KEY(buyer_id) REFERENCES users (id) ON DELETE RESTRICT,
	FOREIGN KEY(moderator_id) REFERENCES users (id) ON DELETE SET NULL
);
CREATE INDEX ix_seller_reviews_buyer_id ON seller_reviews (buyer_id);
CREATE INDEX ix_seller_reviews_status ON seller_reviews (status);
CREATE INDEX ix_seller_reviews_seller_id ON seller_reviews (seller_id);
CREATE TABLE payment_intents (
	id UUID NOT NULL,
	order_id UUID NOT NULL,
	buyer_id UUID NOT NULL,
	attempt_number INTEGER NOT NULL,
	checkout_deadline TIMESTAMP WITH TIME ZONE NOT NULL,
	provider VARCHAR(40) NOT NULL,
	provider_order_id VARCHAR(45) NOT NULL,
	amount_paise INTEGER NOT NULL,
	currency VARCHAR(3) NOT NULL,
	status VARCHAR(24) NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT uq_payment_intents_order_attempt UNIQUE (order_id, attempt_number),
	CONSTRAINT uq_payment_intents_provider_order UNIQUE (provider_order_id),
	CONSTRAINT ck_payment_intents_amount_positive CHECK (amount_paise > 0),
	CONSTRAINT ck_payment_intents_attempt_positive CHECK (attempt_number > 0),
	CONSTRAINT ck_payment_intents_status CHECK (status IN ('active', 'failed', 'user_dropped', 'paid', 'late_success', 'manual_review')),
	FOREIGN KEY(order_id) REFERENCES orders (id) ON DELETE RESTRICT,
	FOREIGN KEY(buyer_id) REFERENCES users (id) ON DELETE RESTRICT
);
CREATE INDEX ix_payment_intents_status ON payment_intents (status);
CREATE TABLE payment_event_anomalies (
	id UUID NOT NULL,
	provider_event_id VARCHAR(120) NOT NULL,
	order_id UUID,
	reason_code VARCHAR(48) NOT NULL,
	original_payload_hash VARCHAR(64),
	received_payload_hash VARCHAR(64) NOT NULL,
	expected_amount_paise INTEGER,
	observed_amount_paise INTEGER,
	observed_currency VARCHAR(3),
	status VARCHAR(16) NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	resolved_at TIMESTAMP WITH TIME ZONE,
	reviewer_id UUID,
	resolution_code VARCHAR(48),
	PRIMARY KEY (id),
	CONSTRAINT uq_payment_event_anomaly_digest UNIQUE (provider_event_id, received_payload_hash),
	CONSTRAINT ck_payment_event_anomaly_status CHECK (status IN ('open', 'resolved')),
	FOREIGN KEY(order_id) REFERENCES orders (id) ON DELETE SET NULL,
	FOREIGN KEY(reviewer_id) REFERENCES users (id) ON DELETE SET NULL
);
CREATE INDEX ix_payment_event_anomalies_provider_event_id ON payment_event_anomalies (provider_event_id);
CREATE INDEX ix_payment_event_anomalies_reason_code ON payment_event_anomalies (reason_code);
CREATE INDEX ix_payment_event_anomalies_status ON payment_event_anomalies (status);
CREATE TABLE order_claims (
	order_id UUID NOT NULL,
	user_id UUID NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	PRIMARY KEY (order_id, user_id),
	CONSTRAINT uq_order_claim_order_user UNIQUE (order_id, user_id),
	FOREIGN KEY(order_id) REFERENCES orders (id) ON DELETE CASCADE,
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE RESTRICT
);
CREATE TABLE user_events (
	id UUID NOT NULL,
	user_id UUID,
	session_key VARCHAR(64),
	event_type VARCHAR(24) NOT NULL,
	auction_id UUID,
	order_id UUID,
	query VARCHAR(120),
	properties JSON NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT ck_user_event_type CHECK (event_type IN ('impression','click','search','watch_add','watch_remove','bid','detail_view')),
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL,
	FOREIGN KEY(auction_id) REFERENCES auctions (id) ON DELETE SET NULL,
	FOREIGN KEY(order_id) REFERENCES orders (id) ON DELETE SET NULL
);
CREATE INDEX ix_user_events_user_id ON user_events (user_id);
CREATE INDEX ix_user_events_event_type ON user_events (event_type);
CREATE INDEX ix_user_events_created_at ON user_events (created_at);
CREATE INDEX ix_user_events_auction_created ON user_events (auction_id, created_at);
CREATE INDEX ix_user_events_type_created ON user_events (event_type, created_at);
CREATE INDEX ix_user_events_session_key ON user_events (session_key);
CREATE INDEX ix_user_events_user_created ON user_events (user_id, created_at);
CREATE TABLE shipment_events (
	provider_event_id VARCHAR(120) NOT NULL,
	shipment_id UUID NOT NULL,
	sequence_number INTEGER NOT NULL,
	status VARCHAR(24) NOT NULL,
	payload_hash VARCHAR(64) NOT NULL,
	previous_event_hash VARCHAR(64),
	event_hash VARCHAR(64) NOT NULL,
	occurred_at TIMESTAMP WITH TIME ZONE,
	received_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	PRIMARY KEY (provider_event_id),
	CONSTRAINT uq_shipment_event_sequence UNIQUE (shipment_id, sequence_number),
	FOREIGN KEY(shipment_id) REFERENCES order_shipments (id) ON DELETE RESTRICT,
	UNIQUE (event_hash)
);
CREATE INDEX ix_shipment_events_shipment_id ON shipment_events (shipment_id);
CREATE TABLE seller_review_reports (
	id UUID NOT NULL,
	review_id UUID NOT NULL,
	reporter_id UUID NOT NULL,
	reason_code VARCHAR(24) NOT NULL,
	details VARCHAR(300) NOT NULL,
	status VARCHAR(16) NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	resolved_at TIMESTAMP WITH TIME ZONE,
	moderator_id UUID,
	PRIMARY KEY (id),
	CONSTRAINT uq_seller_review_report_reporter UNIQUE (review_id, reporter_id),
	CONSTRAINT ck_seller_review_report_status CHECK (status IN ('open', 'resolved', 'dismissed')),
	FOREIGN KEY(review_id) REFERENCES seller_reviews (id) ON DELETE CASCADE,
	FOREIGN KEY(reporter_id) REFERENCES users (id) ON DELETE RESTRICT,
	FOREIGN KEY(moderator_id) REFERENCES users (id) ON DELETE SET NULL
);
CREATE INDEX ix_seller_review_reports_review_id ON seller_review_reports (review_id);
CREATE INDEX ix_seller_review_reports_status ON seller_review_reports (status);
CREATE INDEX ix_seller_review_reports_reporter_id ON seller_review_reports (reporter_id);
CREATE TABLE payment_events (
	provider_event_id VARCHAR(120) NOT NULL,
	order_id UUID NOT NULL,
	payment_intent_id UUID,
	provider_payment_id VARCHAR(80),
	provider_refund_id VARCHAR(80),
	event_type VARCHAR(40) NOT NULL,
	payload_hash VARCHAR(64),
	received_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	PRIMARY KEY (provider_event_id),
	FOREIGN KEY(order_id) REFERENCES orders (id) ON DELETE RESTRICT,
	FOREIGN KEY(payment_intent_id) REFERENCES payment_intents (id) ON DELETE SET NULL
);
CREATE INDEX ix_payment_events_provider_payment_id ON payment_events (provider_payment_id);
CREATE INDEX ix_payment_events_provider_refund_id ON payment_events (provider_refund_id);
CREATE INDEX ix_payment_events_payment_intent_id ON payment_events (payment_intent_id);
CREATE TABLE payment_refunds (
	id UUID NOT NULL,
	order_id UUID NOT NULL,
	payment_intent_id UUID NOT NULL,
	provider_refund_id VARCHAR(40) NOT NULL,
	provider_refund_reference VARCHAR(80),
	requester_id UUID NOT NULL,
	idempotency_key VARCHAR(128) NOT NULL,
	request_hash VARCHAR(64) NOT NULL,
	amount_paise INTEGER NOT NULL,
	currency VARCHAR(3) NOT NULL,
	reason_code VARCHAR(32) NOT NULL,
	status VARCHAR(24) NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT uq_payment_refunds_provider_id UNIQUE (provider_refund_id),
	CONSTRAINT uq_payment_refunds_request_key UNIQUE (requester_id, idempotency_key),
	CONSTRAINT ck_payment_refunds_amount_positive CHECK (amount_paise > 0),
	CONSTRAINT ck_payment_refunds_status CHECK (status IN ('requested', 'pending', 'pending_approval', 'on_hold', 'succeeded', 'cancelled', 'rejected', 'manual_review')),
	FOREIGN KEY(order_id) REFERENCES orders (id) ON DELETE RESTRICT,
	FOREIGN KEY(payment_intent_id) REFERENCES payment_intents (id) ON DELETE RESTRICT,
	FOREIGN KEY(requester_id) REFERENCES users (id) ON DELETE RESTRICT
);
CREATE INDEX ix_payment_refunds_order_id ON payment_refunds (order_id);
CREATE INDEX ix_payment_refunds_status ON payment_refunds (status);
CREATE INDEX ix_payment_refunds_payment_intent_id ON payment_refunds (payment_intent_id);
CREATE TABLE payment_disputes (
	provider_dispute_id VARCHAR(80) NOT NULL,
	order_id UUID NOT NULL,
	payment_intent_id UUID NOT NULL,
	amount_paise INTEGER NOT NULL,
	currency VARCHAR(3) NOT NULL,
	reason_code VARCHAR(32) NOT NULL,
	status VARCHAR(24) NOT NULL,
	previous_order_status VARCHAR(24) NOT NULL,
	respond_by TIMESTAMP WITH TIME ZONE,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	PRIMARY KEY (provider_dispute_id),
	CONSTRAINT ck_payment_disputes_status CHECK (status IN ('open', 'merchant_won', 'merchant_lost', 'closed_other')),
	FOREIGN KEY(order_id) REFERENCES orders (id) ON DELETE RESTRICT,
	FOREIGN KEY(payment_intent_id) REFERENCES payment_intents (id) ON DELETE RESTRICT
);
CREATE INDEX ix_payment_disputes_payment_intent_id ON payment_disputes (payment_intent_id);
CREATE INDEX ix_payment_disputes_order_id ON payment_disputes (order_id);
CREATE INDEX ix_payment_disputes_status ON payment_disputes (status);
REVOKE ALL ON ALL TABLES IN SCHEMA crowd_practice FROM PUBLIC,anon,authenticated;
GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA crowd_practice TO crowd_runtime;
GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA crowd_practice TO crowd_runtime;
ALTER TABLE crowd_practice.users ADD COLUMN demo_role varchar(10) NOT NULL DEFAULT 'buyer' CHECK (demo_role IN ('buyer','seller','admin')), ADD COLUMN resume_hash varchar(64) UNIQUE;
COMMIT;
