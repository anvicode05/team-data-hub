-- 002_raw_and_clean.sql
-- Two separate Postgres schemas (namespaces) so raw and processed data never mix.
--   raw.*   = exactly what the provider sent, never edited
--   clean.* = parsed, typed, de-duplicated rows the web app reads

CREATE SCHEMA raw;
CREATE SCHEMA clean;

-- One row per API call, successful or not.
CREATE TABLE raw.api_responses (
    id              BIGSERIAL PRIMARY KEY,
    provider        TEXT NOT NULL CHECK (provider IN ('finnhub', 'frankfurter', 'gnews')),
    endpoint        TEXT NOT NULL,
    request_params  JSONB NOT NULL DEFAULT '{}'::jsonb,  -- never store API keys here
    status_code     INT  NOT NULL,
    payload         JSONB,                               -- NULL if the body wasn't JSON
    error           TEXT,
    fetched_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    processed_at    TIMESTAMPTZ                          -- NULL = processor hasn't handled it yet
);
-- Processor asks: "give me unprocessed rows for provider X, oldest first".
CREATE INDEX idx_raw_unprocessed ON raw.api_responses (provider, fetched_at)
    WHERE processed_at IS NULL;

CREATE TABLE clean.stock_quotes (
    symbol      TEXT NOT NULL,
    as_of       TIMESTAMPTZ NOT NULL,
    price       NUMERIC(14,4) NOT NULL CHECK (price >= 0),
    change_pct  NUMERIC(8,4),
    raw_id      BIGINT REFERENCES raw.api_responses(id),  -- lineage: which raw row this came from
    PRIMARY KEY (symbol, as_of)      -- re-processing the same quote can't create duplicates
);

CREATE TABLE clean.fx_rates (
    base        TEXT NOT NULL,
    quote       TEXT NOT NULL,
    rate_date   DATE NOT NULL,
    rate        NUMERIC(18,8) NOT NULL CHECK (rate > 0),
    raw_id      BIGINT REFERENCES raw.api_responses(id),
    PRIMARY KEY (base, quote, rate_date)
);

CREATE TABLE clean.news_articles (
    id            BIGSERIAL PRIMARY KEY,
    symbol        TEXT NOT NULL,     -- the watchlist symbol we searched news for
    title         TEXT NOT NULL,
    url           TEXT NOT NULL,
    source_name   TEXT,
    published_at  TIMESTAMPTZ,
    raw_id        BIGINT REFERENCES raw.api_responses(id),
    UNIQUE (symbol, url)
);
CREATE INDEX idx_news_symbol_time ON clean.news_articles (symbol, published_at DESC);
