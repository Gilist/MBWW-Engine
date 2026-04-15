-- =============================================================================
-- MBWW Watch Tracker — PostgreSQL Schema
-- Database: Supabase (PostgreSQL)
-- =============================================================================

-- ---------------------------------------------------------------------------
-- ENUMS
-- ---------------------------------------------------------------------------

CREATE TYPE availability_status AS ENUM (
  'in_stock',
  'low_stock',
  'sold_out',
  'coming_soon',
  'pre_order',
  'unknown'
);

CREATE TYPE sentiment_type AS ENUM (
  'positive',
  'neutral',
  'negative'
);

CREATE TYPE alert_type AS ENUM (
  'restock',
  'low_stock',
  'new_release',
  'pre_order',
  'price_drop',
  'limited',
  'heat_spike',
  'digest'
);

CREATE TYPE alert_frequency AS ENUM (
  'instant',
  'daily',
  'weekly'
);

-- ---------------------------------------------------------------------------
-- watch_categories
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS watch_categories (
  id         SERIAL PRIMARY KEY,
  name       TEXT NOT NULL UNIQUE,
  slug       TEXT NOT NULL UNIQUE
);

-- Seed canonical categories
INSERT INTO watch_categories (name, slug) VALUES
  ('Dive',        'dive'),
  ('Pilot',       'pilot'),
  ('Field',       'field'),
  ('Racing',      'racing'),
  ('Dress',       'dress'),
  ('GMT',         'gmt'),
  ('Sport',       'sport'),
  ('Classic',     'classic'),
  ('Chronograph', 'chronograph')
ON CONFLICT (slug) DO NOTHING;

-- ---------------------------------------------------------------------------
-- brands
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS brands (
  id          SERIAL PRIMARY KEY,
  name        TEXT        NOT NULL UNIQUE,
  slug        TEXT        NOT NULL UNIQUE,
  website_url TEXT        NOT NULL,
  shopify     BOOLEAN     NOT NULL DEFAULT TRUE,  -- TRUE = Shopify store
  active      BOOLEAN     NOT NULL DEFAULT TRUE,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_brands_slug   ON brands (slug);
CREATE INDEX IF NOT EXISTS idx_brands_active ON brands (active);

-- ---------------------------------------------------------------------------
-- watches
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS watches (
  id          SERIAL PRIMARY KEY,
  brand_id    INTEGER     NOT NULL REFERENCES brands (id) ON DELETE CASCADE,
  name        TEXT        NOT NULL,
  slug        TEXT        NOT NULL,
  sku         TEXT,                              -- nullable; populated when available
  category_id INTEGER     REFERENCES watch_categories (id) ON DELETE SET NULL,
  description TEXT,
  image_url   TEXT,
  is_limited  BOOLEAN     NOT NULL DEFAULT FALSE,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),

  UNIQUE (brand_id, slug)
);

CREATE INDEX IF NOT EXISTS idx_watches_brand_id    ON watches (brand_id);
CREATE INDEX IF NOT EXISTS idx_watches_category_id ON watches (category_id);
CREATE INDEX IF NOT EXISTS idx_watches_sku         ON watches (sku);
CREATE INDEX IF NOT EXISTS idx_watches_is_limited  ON watches (is_limited);

-- ---------------------------------------------------------------------------
-- price_history
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS price_history (
  id          BIGSERIAL   PRIMARY KEY,
  watch_id    INTEGER     NOT NULL REFERENCES watches (id) ON DELETE CASCADE,
  price       NUMERIC(10, 2) NOT NULL,
  currency    CHAR(3)     NOT NULL DEFAULT 'USD',  -- ISO 4217
  recorded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_price_history_watch_id      ON price_history (watch_id);
CREATE INDEX IF NOT EXISTS idx_price_history_recorded_at   ON price_history (recorded_at DESC);
CREATE INDEX IF NOT EXISTS idx_price_history_watch_recorded ON price_history (watch_id, recorded_at DESC);

-- ---------------------------------------------------------------------------
-- availability_history
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS availability_history (
  id               BIGSERIAL         PRIMARY KEY,
  watch_id         INTEGER           NOT NULL REFERENCES watches (id) ON DELETE CASCADE,
  status           availability_status NOT NULL DEFAULT 'unknown',
  units_available  INTEGER,           -- NULL when not exposed by source
  recorded_at      TIMESTAMPTZ       NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_avail_history_watch_id      ON availability_history (watch_id);
CREATE INDEX IF NOT EXISTS idx_avail_history_recorded_at   ON availability_history (recorded_at DESC);
CREATE INDEX IF NOT EXISTS idx_avail_history_status        ON availability_history (status);
CREATE INDEX IF NOT EXISTS idx_avail_history_watch_recorded ON availability_history (watch_id, recorded_at DESC);

-- ---------------------------------------------------------------------------
-- reddit_mentions
-- Privacy constraint: NEVER store author username
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS reddit_mentions (
  id         BIGSERIAL    PRIMARY KEY,
  watch_id   INTEGER      NOT NULL REFERENCES watches (id) ON DELETE CASCADE,
  post_id    TEXT         NOT NULL,                      -- Reddit post/comment ID (t3_/t1_ prefix)
  title      TEXT         NOT NULL,
  url        TEXT         NOT NULL,
  sentiment  sentiment_type NOT NULL DEFAULT 'neutral',
  score      INTEGER      NOT NULL DEFAULT 0,            -- Reddit upvote score at time of capture
  created_at TIMESTAMPTZ  NOT NULL DEFAULT NOW(),

  UNIQUE (post_id, watch_id)                             -- prevent duplicate captures
);

CREATE INDEX IF NOT EXISTS idx_reddit_mentions_watch_id   ON reddit_mentions (watch_id);
CREATE INDEX IF NOT EXISTS idx_reddit_mentions_created_at ON reddit_mentions (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_reddit_mentions_sentiment  ON reddit_mentions (sentiment);

-- ---------------------------------------------------------------------------
-- watch_scores
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS watch_scores (
  id                  BIGSERIAL PRIMARY KEY,
  watch_id            INTEGER   NOT NULL REFERENCES watches (id) ON DELETE CASCADE,
  availability_score  NUMERIC(4, 3),    -- 0.000–1.000; NULL when status=unknown
  heat_score_7d       NUMERIC(10, 4) NOT NULL DEFAULT 0,
  heat_score_30d      NUMERIC(10, 4) NOT NULL DEFAULT 0,
  hype_reality_index  NUMERIC(6, 3),    -- NULL until enough data exists
  computed_at         TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_watch_scores_watch_id    ON watch_scores (watch_id);
CREATE INDEX IF NOT EXISTS idx_watch_scores_computed_at ON watch_scores (computed_at DESC);

-- Latest score view (convenience)
CREATE OR REPLACE VIEW latest_watch_scores AS
SELECT DISTINCT ON (watch_id)
  id,
  watch_id,
  availability_score,
  heat_score_7d,
  heat_score_30d,
  hype_reality_index,
  computed_at
FROM watch_scores
ORDER BY watch_id, computed_at DESC;

-- ---------------------------------------------------------------------------
-- users  (subscribers — not auth users)
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS users (
  id         UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
  email      TEXT        NOT NULL UNIQUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_users_email ON users (email);

-- ---------------------------------------------------------------------------
-- user_alerts
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS user_alerts (
  id            BIGSERIAL      PRIMARY KEY,
  user_id       UUID           NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  alert_type    alert_type     NOT NULL,
  brand_id      INTEGER        REFERENCES brands (id) ON DELETE CASCADE,
  watch_id      INTEGER        REFERENCES watches (id) ON DELETE CASCADE,
  category_id   INTEGER        REFERENCES watch_categories (id) ON DELETE SET NULL,
  price_ceiling NUMERIC(10, 2),   -- NULL means no price filter
  frequency     alert_frequency NOT NULL DEFAULT 'instant',
  active        BOOLEAN        NOT NULL DEFAULT TRUE,
  created_at    TIMESTAMPTZ    NOT NULL DEFAULT NOW(),

  -- At least one target must be set
  CONSTRAINT user_alerts_target_check
    CHECK (brand_id IS NOT NULL OR watch_id IS NOT NULL OR category_id IS NOT NULL)
);

CREATE INDEX IF NOT EXISTS idx_user_alerts_user_id    ON user_alerts (user_id);
CREATE INDEX IF NOT EXISTS idx_user_alerts_watch_id   ON user_alerts (watch_id);
CREATE INDEX IF NOT EXISTS idx_user_alerts_brand_id   ON user_alerts (brand_id);
CREATE INDEX IF NOT EXISTS idx_user_alerts_alert_type ON user_alerts (alert_type);
CREATE INDEX IF NOT EXISTS idx_user_alerts_active     ON user_alerts (active);

-- ---------------------------------------------------------------------------
-- alert_log  (deduplication + audit trail)
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS alert_log (
  id            BIGSERIAL    PRIMARY KEY,
  user_id       UUID         NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  watch_id      INTEGER      REFERENCES watches (id) ON DELETE SET NULL,
  alert_type    alert_type   NOT NULL,
  sent_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
  email_subject TEXT         NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_alert_log_user_id    ON alert_log (user_id);
CREATE INDEX IF NOT EXISTS idx_alert_log_watch_id   ON alert_log (watch_id);
CREATE INDEX IF NOT EXISTS idx_alert_log_alert_type ON alert_log (alert_type);
CREATE INDEX IF NOT EXISTS idx_alert_log_sent_at    ON alert_log (sent_at DESC);

-- Composite index to power the "never send twice" deduplication query
CREATE INDEX IF NOT EXISTS idx_alert_log_dedup
  ON alert_log (user_id, watch_id, alert_type, sent_at DESC);
