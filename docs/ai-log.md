# AI Working Log and Reflection

I used Claude as a development assistant and learning resource throughout this assessment. I used it to clarify requirements, explore implementation approaches and troubleshoot issues, and I made an effort to understand its suggestions rather than simply accept generated code. AI sped up my work, but its output still had to be reviewed, tested and validated.

## 1. Three most useful ways AI assisted me

**1. Understanding the requirements and planning the work**
*Instruction: "make me understand this from basics, what are we supposed to do"*
AI broke the brief into smaller tasks, explained how the components fit together, suggested a use case (a market-data dashboard for teams) and organised the work into stages.

**2. Learning while building**
*Instruction: "lets start, while doing each step teach me"*
It built the project in parts (database, data pipeline, web app), ran the tests before giving me the files, and explained each file. I used the explanations to understand the database, pipeline and app structure, and tried the SQL exercises myself.

**3. Cloud deployment**
*Instruction: "if not gcp what else can we use, what does the doc say"*
Azure for Students could not verify my university ID. AI checked which clouds the brief allows, helped me switch to Google Cloud, and wrote one setup script that creates the database, website, scheduled jobs and secrets.

## 2. When AI was incorrect and how I identified it

**1. Insecure dependency versions:** some initially suggested package versions had known vulnerabilities. Running `pip-audit` while setting up the CI pipeline flagged them before deployment; I updated the versions and re-ran the tests. The same scan now runs in GitHub Actions on every push.

**2. Misleading market data after deployment:** the live site showed AAPL at $232, but its chart started near $340. The demo data was timestamped as current, so it looked newer than the real prices. I noticed the mismatch, removed the demo rows and fixed the seed data.

**3. Commands that didn't fit my machine:** my Mac needed `python3` instead of `python`, Docker wasn't installed, and comments placed after commands broke my terminal. I used the error messages to find and fix each one.

## 3. Something new I learned

Google Cloud: Cloud Run, Cloud SQL and Secret Manager. I learned it by deploying the app and fixing real problems: setting up billing, fixing a missing API key, and realising that I had been running SQL commands against my laptop's local database rather than the cloud database. I identified the mix-up by checking the PostgreSQL server version each connection reported (16 on the cloud instance, 19 locally). Deploying turned out to be mostly configuration, credentials and connectivity, not just code.

## 4. Three questions I would ask stakeholders before version 2

1. **Data isolation:** should organisations be fully separate entities with isolated data, or teams within a single organisation?
2. **Freshness and cost:** how often should market data update, and what budget is there for paid data APIs?
3. **Access management:** should managers be able to invite team members, or only administrators?

## 5. What I would improve with one more week

* **Validate stock symbols:** check that a ticker exists before saving it, so users aren't left with a card that never loads (evaluation case 12).
* **News coverage:** show relevant news for every symbol, not only the busiest one.
* **Pipeline monitoring:** alert administrators when the data pipeline fails.
* **Infrastructure as code:** move the cloud setup to Terraform for repeatable deployments.
* **Caching:** cache dashboard data to reduce database load and speed up pages.