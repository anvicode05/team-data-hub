# AI working log and reflection (Part C)

> DRAFT: rewrite every section in your own words and check each claim is true for you before submitting.

I used Claude (chat, with code execution) as a pair-programmer and tutor throughout, and asked it to explain each file before I committed it.

## The three most useful things AI did, and what I asked
1. **Turned the open brief into a plan with assumptions.** I asked: *"Make me understand this from basics, what are we supposed to do, I want to do it till the 19th."* It broke the brief into requirements, proposed a market-watch use case with three free providers, and listed the uncertainties to ask about.
2. **Wrote and tested code in small steps, then taught it to me.** I asked it to *"teach me while doing each step."* For each step (schema → pipeline → web app → cloud) it ran the tests in its own sandbox before handing over files, then explained the code line by line with exercises (e.g. writing the JOIN queries myself in psql).
3. **Scripted the cloud setup.** I asked it to deploy to Google Cloud after Azure failed. It produced `infra/gcp_setup.sh`, so the whole environment is reproducible from one command, with secrets piped from `.env` instead of pasted anywhere.

## Times AI was wrong or misleading, and how I caught it
1. **Vulnerable dependency versions.** The versions it first pinned (e.g. starlette, authlib) had known CVEs. pip-audit, the dependency scan we added to CI, flagged them before deployment, and we upgraded and re-ran all tests.
2. **Fake seed data hid real prices in production.** Seed prices were timestamped `now()`, so on a weekend they looked newer than Finnhub's real Friday close, and the live site showed $232.10 for AAPL while the chart started near $340. I noticed the mismatch on the deployed dashboard; we deleted rows with `raw_id IS NULL` (no API lineage) and dated seed data a week back.
3. **Commands that didn't match my machine.** It assumed `python` (macOS has `python3`), Docker (not installed), and put `# comments` after commands, which my zsh passed to pytest as an argument. I caught these from the error messages and it corrected course.
4. **A stale check.** It reported "Google sign-in is not configured" on the live site; the secrets existed, and a fresh check showed the button. Its web-fetch tool had served a cached page. Lesson: verify with the real system, not the tool's summary.

## A technology I hadn't used before, and how I learned it
**Google Cloud Run + Cloud SQL** (and Workload Identity Federation). I learned by deploying step by step and fixing real errors: missing billing, missing API key secrets, the Cloud SQL Auth Proxy needing application-default credentials, and the difference between connecting to my local Postgres and the cloud one (`server 16.16` in the psql banner).

## Three questions I'd ask stakeholders before version 2
1. Are organisations separate client companies (strict isolation, possibly separate databases) or departments of one company (shared data is fine)?
2. How fresh must data be, and is there budget for paid data plans? That decides polling frequency and whether news by ticker is good enough.
3. Who should be able to invite people: only admins, or managers too? And do you need an audit log of who changed what?

## With one more week
- Fix the known weaknesses in `docs/evaluation.md`: validate tickers before saving, news balanced per symbol, fail the job when all fetches fail, alerts on stale data.
- Define the infrastructure in Terraform instead of a shell script.
- Add a raw-data retention job, collector rate limiting, and a 5-minute dashboard cache.
- Add an audit log table for role and watchlist changes.
