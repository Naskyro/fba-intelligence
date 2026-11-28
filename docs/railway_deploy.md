# Deploying FBA Intelligence to Railway

Railway hosts the dashboard 24/7 and runs the daily scan automatically.
You never need to leave your laptop on.

---

## One-time setup (takes ~10 minutes)

### Step 1 — Push code to GitHub

If you haven't already:
1. Go to github.com → New repository → name it `fba-intelligence` → Private
2. In your terminal:
```
cd "C:\FBA Tool"
git remote add origin https://github.com/YOUR_USERNAME/fba-intelligence.git
git push -u origin master
```

### Step 2 — Create Railway project

1. Go to railway.app → Log in (use GitHub)
2. Click **New Project** → **Deploy from GitHub repo**
3. Select your `fba-intelligence` repo
4. Railway auto-detects the Dockerfile and starts building

### Step 3 — Add PostgreSQL database

1. In your Railway project, click **+ New** → **Database** → **PostgreSQL**
2. Railway automatically sets `DATABASE_URL` as an environment variable — no manual config needed

### Step 4 — Add a Volume (persistent storage for scan files)

1. Click your web service → **Volumes** tab → **Add Volume**
2. Mount path: `/workspace/digests`
3. This keeps your scan results and portfolio between restarts

### Step 5 — Set environment variables

In your Railway web service → **Variables** tab, add:

| Variable | Value |
|----------|-------|
| `KEEPA_API_KEY` | Your Keepa API key |
| `KEEPA_LIVE_MODE` | `true` |
| `KEEPA_PLAN_RATE` | `20` |
| `KEEPA_TOKEN_BUDGET` | `500` |
| `SAS_INTEGRATION_TOKEN` | Your Seller Amp token (if set up) |

`DATABASE_URL` is added automatically by Railway's PostgreSQL plugin.

### Step 6 — Set up the daily cron job

1. In your Railway project, click **+ New** → **Empty Service**
2. Name it `daily-runner`
3. Connect it to the same GitHub repo
4. In **Settings** → **Start Command**:
   ```
   python scripts/railway_daily.py
   ```
5. In **Settings** → **Cron Schedule**:
   ```
   0 8 * * *
   ```
   (runs at 8AM UTC every day — adjust for your timezone if needed)
6. Add the same environment variables as the web service

---

## After deployment

- **Dashboard URL**: Railway gives you a public URL like `https://fba-intelligence-production.up.railway.app`
- **Daily scan**: runs automatically at 8AM UTC, writes results to the Volume
- **Logs**: click your service → **Logs** tab to see what's happening

---

## Costs

Railway's Hobby plan is $5/month and covers:
- Always-on web service (dashboard)
- PostgreSQL database
- 500 GB volume storage
- Cron job

That's less than the cost of leaving a laptop running 24/7.

---

## Pushing updates

Whenever you want to update the app:
```
cd "C:\FBA Tool"
git add -A
git commit -m "your change"
git push
```
Railway auto-deploys on every push.
