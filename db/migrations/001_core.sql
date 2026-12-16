-- 001_core.sql
-- Who exists and who belongs where: organisations -> teams -> users.
-- Roles:
--   Admin   = users.is_admin = true (app-wide, not tied to a team)
--   Manager = team_memberships.role = 'manager' (owns one or more teams)
--   Member  = team_memberships.role = 'member'

CREATE TABLE organisations (
    id          BIGSERIAL PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE teams (
    id          BIGSERIAL PRIMARY KEY,
    org_id      BIGINT NOT NULL REFERENCES organisations(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (org_id, name)            -- two orgs may both have an "Equities" team
);

CREATE TABLE users (
    id          BIGSERIAL PRIMARY KEY,
    email       TEXT NOT NULL UNIQUE, -- matched against the Google sign-in email
    full_name   TEXT,
    org_id      BIGINT REFERENCES organisations(id) ON DELETE SET NULL,
    is_admin    BOOLEAN NOT NULL DEFAULT false,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (email = lower(email))     -- store emails lower-case so lookups are exact
);

-- Many-to-many: a user can be in several teams, with a role in each.
CREATE TABLE team_memberships (
    team_id     BIGINT NOT NULL REFERENCES teams(id) ON DELETE CASCADE,
    user_id     BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role        TEXT NOT NULL CHECK (role IN ('manager', 'member')),
    added_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (team_id, user_id)
);
-- The PK index starts with team_id ("who is in team X?").
-- This one answers the other common question: "which teams is user Y in?"
CREATE INDEX idx_memberships_user ON team_memberships (user_id);

-- What each team tracks. This is the link between shared market data and a team.
CREATE TABLE watchlist_items (
    id          BIGSERIAL PRIMARY KEY,
    team_id     BIGINT NOT NULL REFERENCES teams(id) ON DELETE CASCADE,
    kind        TEXT NOT NULL CHECK (kind IN ('stock', 'fx')),
    symbol      TEXT NOT NULL,       -- 'AAPL' for stocks, 'USD/INR' for fx
    added_by    BIGINT REFERENCES users(id) ON DELETE SET NULL,
    added_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (team_id, kind, symbol)
);
CREATE INDEX idx_watchlist_symbol ON watchlist_items (kind, symbol);
