# Uploading Torvik's files by hand

BartTorvik refuses GitHub's servers, so the daily job often can't download its women's files. You can download them in your browser and upload them here; the next update uses them.

## Each time (about 2 minutes)

1. **Download both files** in your browser (each link saves a CSV; keep the file names):
   - Ratings: https://barttorvik.com/ncaaw/2027_team_results.csv → `2027_team_results.csv`
   - Schedule and box scores: https://barttorvik.com/ncaaw/2027_super_sked.csv → `2027_super_sked.csv`
2. **Upload them here:** on GitHub, open this `data/manual` folder, click **Add file → Upload files**, drag in both files, and click **Commit changes** (commit directly to `main`). Uploading again replaces the old files.
3. **Wait:** the upload starts the *Daily update* job by itself. It takes about 2 minutes, then the site shows Torvik's data. The source badges say "manual upload from <date>" (hover them).

Next season, the files start with the new season's end year (2028 for 2027-28).

## Or hand them to Claude Code

Attach the two downloaded files in a Claude Code session on this repo and ask for them to be processed. It runs

```bash
python -m ncaawbb.tools.ingest_manual <file> <file>
```

which recognizes each file by its contents (so a browser's " (1)" rename doesn't matter), checks it with the site's own parsers and team list, reports how current it is, and copies it here under the right name. Committing the files to `main` then starts the update.

## How long an upload counts

- **The day you upload it and the next day:** used straight away, without trying Torvik first.
- **Up to 7 days old:** used only if Torvik refuses that day's download.
- **Older:** ignored. The site then runs on its other sources (Torvik's columns empty, the in-house rating on ESPN's scores).

So uploading once or twice a week keeps Torvik's data reasonably current; daily keeps it fully current. The date that counts is the upload (commit) date, in US Eastern time.

## If something looks wrong

- **When uploading on GitHub, the file names must match exactly** (`<season>_team_results.csv`, `<season>_super_sked.csv`). A browser that adds " (1)" to a name will make the upload be ignored. (The Claude Code route renames them for you.)
- **A file that can't be read** (for example an HTML page saved by mistake) is skipped, and the run log says so; the rest of the site still updates.
