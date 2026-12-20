-- seed.sql — demo data for local dev and for assessors.
-- Safe to re-run: TRUNCATE wipes everything first.
-- Replace the *.example.com emails with the real Google accounts you'll sign in with.

TRUNCATE organisations, users, raw.api_responses,
         clean.stock_quotes, clean.fx_rates, clean.news_articles
         RESTART IDENTITY CASCADE;

INSERT INTO organisations (name) VALUES
    ('Acme Capital'),        -- id 1
    ('Globex Research');     -- id 2

INSERT INTO teams (org_id, name) VALUES
    (1, 'Equities'),         -- id 1
    (1, 'FX Desk'),          -- id 2
    (2, 'Tech Research');    -- id 3

INSERT INTO users (email, full_name, org_id, is_admin) VALUES
    ('admin@hub.example.com',     'Asha Admin',     NULL, true),   -- id 1, app-wide admin
    ('manager@acme.example.com',  'Manoj Manager',  1,    false),  -- id 2
    ('member@acme.example.com',   'Meera Member',   1,    false),  -- id 3
    ('fx@acme.example.com',       'Farhan FX',      1,    false),  -- id 4
    ('lead@globex.example.com',   'Gita Lead',      2,    false),  -- id 5
    ('analyst@globex.example.com','Arjun Analyst',  2,    false);  -- id 6

INSERT INTO team_memberships (team_id, user_id, role) VALUES
    (1, 2, 'manager'),   -- Manoj manages Equities
    (1, 3, 'member'),    -- Meera is in Equities
    (2, 2, 'manager'),   -- Manoj also manages FX Desk
    (2, 4, 'member'),
    (3, 5, 'manager'),
    (3, 6, 'member');

INSERT INTO watchlist_items (team_id, kind, symbol, added_by) VALUES
    (1, 'stock', 'AAPL',    2),
    (1, 'stock', 'MSFT',    2),
    (1, 'stock', 'INFY',    2),
    (2, 'fx',    'USD/INR', 2),
    (2, 'fx',    'EUR/INR', 2),
    (3, 'stock', 'NVDA',    5),
    (3, 'stock', 'MSFT',    5);  -- MSFT is tracked by two teams in different orgs

-- A little processed data so the dashboards aren't empty before the first real fetch.
-- Dated a week back on purpose: real API data (always newer) must win the "latest" query.
-- (Bug found in the first cloud deploy: seed rows stamped now() hid real weekend prices.)
INSERT INTO clean.stock_quotes (symbol, as_of, price, change_pct) VALUES
    ('AAPL', now() - interval '8 days', 231.40,  0.85),
    ('AAPL', now() - interval '7 days',                      232.10,  0.30),
    ('MSFT', now() - interval '8 days', 455.20, -0.40),
    ('MSFT', now() - interval '7 days',                      456.75,  0.34),
    ('INFY', now() - interval '7 days',                       19.85, -1.10),
    ('NVDA', now() - interval '8 days', 138.10,  2.10),
    ('NVDA', now() - interval '7 days',                      139.55,  1.05);

INSERT INTO clean.fx_rates (base, quote, rate_date, rate) VALUES
    ('USD', 'INR', current_date - 8, 84.9100),
    ('USD', 'INR', current_date - 7,     85.0200),
    ('EUR', 'INR', current_date - 8, 89.3000),
    ('EUR', 'INR', current_date - 7,     89.1500);
