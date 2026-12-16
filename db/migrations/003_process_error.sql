-- 003_process_error.sql
-- If a raw row can't be parsed (bad JSON shape, unknown symbol...), the processor records
-- why here instead of crashing or silently skipping it. The raw payload itself is untouched.
ALTER TABLE raw.api_responses ADD COLUMN process_error TEXT;
