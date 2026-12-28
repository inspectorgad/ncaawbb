# ncaawbb

Composite rankings for every NCAA Division I women's basketball team (363 in 2026-27), built from free public rating systems. It is the women's twin of the men's dashboard ([ncaambb](https://github.com/inspectorgad/ncaambb), live at https://inspectorgad.github.io/ncaambb/); see [PLAN-ncaawbb.md](PLAN-ncaawbb.md) for the build plan.

**Live site:** https://inspectorgad.github.io/ncaawbb/ (once the daily job has run from `main`)

**Status:** all eight phases of the plan built. A GitHub Actions job runs twice each morning in season, rebuilds the rankings and publishes the dashboard to GitHub Pages.

| Source | Feeds | Notes |
|---|---|---|
| BartTorvik women's T-Rank | Predictive (weight 0.50), Resume (WAB), stats | CSV |
| Warren Nolan women's ELO | Predictive (0.30) | HTML. Chess-style ELO from wins and losses only (no margins) |
| In-house rating | Predictive (0.20), stats | Our own opponent- and site-adjusted scoring margin, fit to BartTorvik's women's schedule file |
| NCAA.com women's NET | Resume (0.60) | Skipped until the first NET of the season (usually early December) |
| Warren Nolan women's NET | Resume (backup for NCAA.com) | Its re-creation of the NET, used until the NCAA's own appears |
| BartTorvik women's schedule file | In-house rating, team pages, game predictions | CSV with every game's date, site, score and box score; downloaded once per run |
| Torvik files uploaded by hand | Torvik and the schedule file | See [data/manual/README.md](data/manual/README.md) |
| ESPN women's scoreboard | Backup for the schedule file | Only when Torvik refuses and there's no saved copy under 3 days old. Scores, sites and dates, but no possessions or box scores (see *Header badges*) |
| AP & Coaches polls | Display only | From Warren Nolan's polls page |
| ESPN player statistics | Players tab | JSON, about three pages a day (most minutes first) |
| Projected NCAA field | Display only | **Our own projection** (`src/ncaawbb/bracket.py`): no free women's bracketology consensus exists |

**Not available for women:** ESPN BPI and strength of record (ESPN doesn't offer them for women), Haslametrics and TeamRankings (no women's ratings found), CollegeBasketballData (men's games only), BartTorvik's player file (empty for women), the Bracket Matrix (men's only) and Massey (blocks automated requests). Only free sources are used, and no bot check or block is ever worked around.

## Reading the dashboard

This section is also published as the dashboard's **guide page** (`site/guide.html`, linked from "ⓘ What do these columns mean?"). After editing it, rebuild the page with `python -m ncaawbb.tools.build_guide`; a test fails if the two drift apart.

### Rankings table

Use the **Predictive / Resume** toggle to choose which composite the **#** column and default sort follow. Click any heading to sort, and click again to reverse. Hover over a heading for a short reminder of its meaning.

| Column | What it means | Better is |
|---|---|---|
| **#** | Rank in the selected composite (Predictive or Resume). | Lower |
| **±** | Rank change since the previous daily update, for the selected composite (see *Story cards and trends*). | ▲ |
| **Team** | School name, with its conference in grey. Click it to open the team page. | – |
| **W-L** | Wins and losses so far. Sorting uses win percentage, adjusted slightly so a 1-0 team doesn't outrank a 10-1 team. | – |
| **Pred** | **Predictive composite rank:** how good the team is, i.e. who would win on a neutral floor. It blends Torvik (weight 50%), Warren Nolan's ELO (30%) and our in-house rating (20%). | Lower |
| **Resume** | **Resume composite rank:** what the team has *earned* with its results, the way the selection committee thinks. It blends NET (60%) and Torvik wins above bubble (40%). ESPN's strength of record isn't offered for women. Until the NCAA publishes its NET (early December), Warren Nolan's version of the NET is used. | Lower |
| **Gap** | Pred rank minus Resume rank, showing where quality and results disagree. **▲** means the results look better than the quality ("lucky" or a soft schedule). **▼** means the team is better than its results ("unlucky" or a tough schedule). For example, a team 2nd in Pred and 109th in Resume shows ▼107. | Near 0 = consistent |
| **AdjEM** | **Adjusted efficiency margin:** points per 100 possessions the team outscores an average D1 opponent by, adjusted for opponent strength and game location. It is AdjO minus AdjD, and the best one-number summary of team strength. Averaged from Torvik and the in-house rating. | Higher |
| **AdjO** | **Adjusted offense:** points scored per 100 possessions against an average D1 defense. The small grey number is its rank. | Higher |
| **AdjD** | **Adjusted defense:** points *allowed* per 100 possessions against an average D1 offense. The small grey number is its rank. | **Lower** |
| **Tempo** | Possessions per 40 minutes, i.e. how fast the team plays. A style measure, not good or bad (rank 1 = fastest). | – |
| **SOS** | **Strength of schedule** rank, averaged from Torvik and the in-house rating (the average rating of D1 opponents played). 1 = toughest schedule played so far. | Lower = tougher |
| **Trend** | A small line of the team's Predictive rank over the last two weeks (see *Story cards and trends*). | Rising |
| **Agree** | How much the three predictive systems **disagree** about the team: the spread of their ratings, in standard deviations. Below about 0.15 means they broadly agree; around 0.30 or more means they see the team quite differently, so treat its rank with more caution. Warren Nolan's ELO uses only wins and losses, so it disagrees most with teams whose margins are unusually big or small. | Lower = more agreement |

The **Today's story** cards above the table, and the **±** and **Trend** columns, are explained in detail under *Story cards and trends* below.

**Source columns:** tick this checkbox to show each site's own number next to the composites.

| Column | Source | What it is |
|---|---|---|
| **Torvik** | BartTorvik | Torvik's overall rank |
| **ELO** | Warren Nolan | Chess-style ELO rank, built from wins and losses only (margins don't count) |
| **In-house** | Our own rating | Rank by our opponent- and site-adjusted scoring margin (see *Composite* below) |
| **NET** | NCAA (Warren Nolan's version until then) | The ranking the selection committee uses. Until the NCAA publishes its own each season (early December), Warren Nolan's re-creation is shown. |
| **WAB** | Torvik | **Wins above bubble:** wins compared with what a bubble-level tournament team would have against the same schedule (+2.0 = two wins better) |
| **AP** | AP Top 25 (via Warren Nolan) | Media poll rank. Blank = unranked. Display only, not in either composite. |
| **Coaches** | Coaches Poll (via Warren Nolan) | Coaches' poll rank. Blank = unranked. Display only. |
| **Seed** | Our projection | Our projected NCAA tournament seed (* = automatic bid). Blank = not in our projected field. Display only; see *Bracket*. |

A source column appears only when that source has data (for example, Coaches stays hidden until the poll is listed).

**Divider lines:** when the table is sorted by rank, lines mark the **Top 25** and **Top 50**, and the top-25 rank numbers are highlighted. Team logos come from ESPN.

**Shading:** a blue tint marks the **top half of D1** in that column; the darker the tint, the closer to #1. The bottom half is unshaded so strong teams stand out. Tempo and Agree are never shaded because neither is a good-or-bad measure.

**Early season:** Resume and Gap swing a lot while teams have played only a handful of games. Pred is more stable, because Torvik carries over preseason expectations and the in-house rating starts each team at its conference's average.

**Composite:** each input is turned into a z-score across D1 (rank-only inputs such as NET via their percentile), then each team's z-scores are averaged with the weights above, rescaled over the inputs it has. With four or more inputs the highest and lowest would be dropped first; with three, nothing is dropped. Weights live in `config/weights.yaml`.

**The in-house rating:** only two free women's predictive ratings could be found, and a composite needs at least three inputs, so we built one. It fits every completed D1-vs-D1 game: each team's points per 100 possessions = D1 average + its offense + the opponent's defense ± half the home-court edge. Each team starts at its conference's average and moves away as its games build up (ridge regression). It has the lowest weight and is never used alone. Its ranks track Torvik's closely (rank correlation 0.97 on Dec 1, 2026).

### Story cards and trends

**Today's story cards** sit above the rankings table and pick out what's notable today, so you don't have to scan 363 rows. Each row shows the team's logo and name, its current Predictive rank in grey (e.g. #53), and the card's key number on the right. Click a team to open its page.

| Card | What it shows | How teams are picked |
|---|---|---|
| **Rising** | Teams climbing fastest | Biggest Predictive rank gains since the previous daily update (▲7 = up seven places), among teams in the top 100. The cutoff keeps a jump from #300 to #250 off the card. |
| **Falling** | Teams dropping fastest | Biggest Predictive drops since the previous update (▼12), among teams that were in the top 100 |
| **Under-rewarded** | Good teams whose results haven't caught up | Top-50 Predictive teams with the largest gap between quality and resume. "▼122" means the Resume rank is 122 places worse than the Predictive rank, often from a tough early schedule or close losses. Their resume will likely improve if they keep playing this well. |
| **Systems disagree** | Teams the rating systems can't agree on | Top-50 teams with the biggest spread between Torvik, Warren Nolan's ELO and the in-house rating. "Spread 0.65" is high; under about 0.15 means near-consensus. Treat these teams' ranks with the most caution. |
| **Projected field** | Movement in and out of our projected NCAA field | Teams that joined (+ in) or dropped out of (− out) our projected field (see *Bracket*) since the previous update |

**When they fill in:**
- **Under-rewarded** and **Systems disagree** use only today's data, so they always show.
- **Rising**, **Falling** and **Projected field** compare against the previous daily update. They fill in once a normal day's games have been played between two updates.
- An empty card says when it will fill in.

**The ± column** is the rank change since the previous daily update, for whichever composite the Predictive/Resume toggle shows:
- **▲3** means up three places; **▼2** means down two; **0** means no change.
- **–** means there's no earlier update to compare with, for example a team missing from the previous day's data.
- Click the heading to sort, and the biggest risers go to the top.

**The Trend column** is a small line chart of each team's **Predictive rank over the last two weeks**:
- **Up means better.** Rank 1 sits at the top, so a line climbing to the right means the team is improving.
- **The dot is today**, at the right end.
- **Hover over the line** to see the exact rank on each date.
- **Small wiggles are flattened:** every line is drawn on at least a 5-place scale, so a team moving between #3 and #4 doesn't look like it's swinging wildly.
- **Sorting** by Trend orders teams by their 7-day change.
- **When it shows:** it needs three daily updates of history and shows "–" until then. After that it grows by one point a day, up to two weeks.

**Reading the ± and Trend columns together:** ± is today's move, and Trend shows whether it's part of a pattern. A ▲5 on a steadily rising line means something different from a ▲5 on a line that's been bouncing up and down. A team page's *Rank over the season* chart shows the full history at a larger size.

### Team page

Click any team name to open its page.

**Site header:** the **Men's** link (top right) opens the men's dashboard; ◐ switches light and dark mode.

**Header:** a band in the school's colors with its logo, AP rank (if ranked), mascot (from the men's list, so a few schools' women's nicknames may differ), conference and record, plus a **Last 5** strip of recent results (W/L; hover a box for the date, score and opponent). **← All teams** returns to the table with your sort and filters kept.

**Summary tiles:**

| Tile | What it shows |
|---|---|
| **Predictive** | Composite quality rank with its change since the previous update (▲/▼), its z-score and how many sources fed it |
| **Resume** | Composite results rank, with z-score and source count (NET and WAB) |
| **Gap** | Predictive rank minus Resume rank. ▼ under-rewarded so far, ▲ results flattering the team. |
| **AdjEM / AdjO / AdjD** | Cross-source efficiency numbers and their D1 rank (AdjD: lower is better) |
| **Tempo** | Possessions per 40 minutes, ranked from fastest |
| **Schedule** | Strength-of-schedule rank, averaged across sources (1 = toughest) |

**About z-scores:** a z-score is how many standard deviations a team sits above the D1 average. 0 is an average D1 team, +1 is roughly top 15%, +2 roughly top 2–3% (about the top 10 teams), and +2.5 is elite.

**Source agreement (dot chart):** each system's opinion of the team on one shared z-score scale.
- **Blue dots (Predictive):** Torvik, Warren Nolan ELO and the in-house rating.
- **Orange dots (Resume):** NET and Torvik WAB.
- **Dashed line:** the composite score for that group.
- **How to read it:** dots bunched together mean the systems agree. A dot far from the others means that system sees the team differently; hover over it for the system's own number and rank.

**Rank over the season (line chart):** Predictive rank (blue) and Resume rank (orange) day by day. Rank 1 is at the top, so a rising line means improvement. Hover for a given day's ranks. It needs at least two days of history before it draws.

**Four factors (table):** the four stats that best explain winning, for offense (this team) and defense (what opponents do against it), each with its D1 rank (1 = best). Computed from games against D1 opponents only.

| Factor | Meaning | Better offense |
|---|---|---|
| **Effective FG %** | Field-goal % with 3-pointers counted 1.5×, since they're worth more | Higher |
| **Turnover %** | Turnovers per 100 possessions | Lower |
| **Offensive rebound %** | Share of the team's missed shots it rebounds | Higher |
| **Free throw rate** | Free-throw attempts per 100 field-goal attempts | Higher |

For defense, each is reversed: a low opponent eFG%, a high opponent turnover % and so on rank best.

**Game log (table):** every game so far with the result and score, plus the rest of the schedule. The schedule file has dates but no tip-off times. **Pred** is our win chance and predicted score for that game, locked on game day, with ✓ or ✗ once it's played (see [Games](#games)). "vs" is a home game, "@" an away game, and "(N)" a neutral site; "conf" marks a conference game. The grey number is the opponent's Predictive rank, and opponents link to their own pages.

**Season stats (table):** points, shooting percentages (FG, 2-point, 3-point, free throw, true shooting), 3-point attempts, rebounds, offensive rebounds, assists, turnovers, steals and blocks. Values are per game except percentages, from games against D1 opponents. Each has a D1 rank for the team and for its **opponents** (what teams have done against it), where a low opponent figure ranks well.

The four factors, game log and season stats are computed from the box scores in BartTorvik's women's schedule file, the same download the in-house rating uses.

**Ratings by source (table):** each system's raw numbers.

| Column | Meaning |
|---|---|
| **Rating** | The system's own rating. Torvik and the in-house rating use efficiency margin (points per 100 possessions better than average); Warren Nolan's ELO is a chess-style rating where 1500 is average. The scales differ, which is why the composite converts them to z-scores. |
| **Rank** | That system's own rank for the team |
| **Off / Def** | Offensive and defensive efficiency in points per 100 possessions (Def: lower is better). ELO has none. |
| **Tempo** | Torvik's pace estimate |

**Resume (table):**

| Row | Meaning |
|---|---|
| **NET rank** | The ranking the selection committee uses, and whose version it is: the NCAA's own once published (early December), Warren Nolan's re-creation until then |
| **Torvik wins above bubble** | Wins versus a bubble-level tournament team's expected wins against the same schedule, with its rank |
| **Torvik projected record** | Torvik's projected final record |
| **AP poll / Coaches poll** | Poll rank and voting points, or "unranked" |
| **Our projected seed** | Our projected NCAA tournament seed, whether it's an automatic bid or a First Four spot, or the team's bubble status (see *Bracket*) |
| **Quadrant record** | Wins and losses in the NCAA's four quadrants, which weigh each game by opponent quality *and* where it was played. Q1 is the hardest (e.g. a road game at a top-75 team) and Q4 the easiest. It appears once the NCAA publishes its NET. |

### Offense vs Defense

Every D1 team as a point: **adjusted offense** across (further right = scores more per 100 possessions) and **adjusted defense** up (higher = allows fewer points). The values are averaged from Torvik and the in-house rating.

- **Quadrants:** the solid lines are the D1 averages. Top-right teams are above average at both ends ("Strong both ends"), top-left are defense-first, bottom-right are offense-first, and bottom-left are below average at both.
- **Dashed diagonals** connect teams with the same efficiency margin (EM = offense − defense). Moving toward the top-right corner crosses into higher margins.
- **Highlight** picks which teams show as logos: the Predictive top 25, the top 50, or one conference. Everyone else is a grey dot.
- Hover over a team for its record, ranks and efficiency numbers; click or tap to open its page.

### Conferences

Conferences ranked by their teams' **average AdjEM**.

| Column | Meaning |
|---|---|
| **Avg AdjEM** | Average adjusted efficiency margin of the conference's teams |
| **Field** | How many of its teams are in our projected NCAA field (see *Bracket*) |
| **Strip** | Each dot is one team, on the same scale for every conference. Blue = in our projected field, grey = not. The black line is the conference average. |

Hover over a dot for the team; click or tap to open its page.

### Bracket

**Our own projection** of the 68-team NCAA tournament field, laid out by seed line 1–16. It is not a consensus of bracketologists: the men's site uses the Bracket Matrix, but there is no free consensus feed for the women's tournament.

How it's built (`src/ncaawbb/bracket.py`):
1. **Selection score:** the average of a team's Predictive and Resume z-scores.
2. **Automatic bids:** each conference's best team by that score gets the bid (marked *), standing in for the conference tournament champion.
3. **At-large bids:** the best remaining teams by the same score fill the field to 68.
4. **First Four:** the four lowest at-large teams and the four lowest automatic qualifiers play in pairs, so their seed lines show more than four teams.
5. **Seeds:** best first, four per line.

Each team shows whether it's an automatic or at-large bid, and its Predictive (P) and Resume (R) ranks. **Bubble** lists the last four at-large teams in and the first eight teams out. Teams still moving up to D1 can't play in the tournament; the projection doesn't account for that. Early in the season, before conference play, the automatic bids especially are guesses.

### Players

**Top 50 players** by our own composite rating. Advanced player metrics (win shares, box plus/minus, PORPAG) aren't freely available for women's basketball, and ESPN's PER is blank for women, so this one is built from **box-score totals** on ESPN, the same way as the team composite:

| Metric | Meaning |
|---|---|
| **GmSc/40** | **Game Score per 40 minutes:** John Hollinger's one-number summary of a box score (points, shooting, rebounds, assists, steals, blocks, minus misses, turnovers and fouls), scaled to 40 minutes. ESPN doesn't split offensive and defensive rebounds, so every rebound counts 0.4. |
| **Scoring/40** | **Scoring value per 40:** points per 40 minutes above what an average eligible player would score on the same shots (true-shooting attempts). It rewards scoring a lot *and* efficiently: +5 is excellent, a minus means below-average efficiency. |
| **STL+BLK/40** | Steals plus blocks per 40 minutes, so defense counts for something. |

- **Score:** each metric becomes a z-score among **eligible** players (0 = an average eligible player, +2 is excellent), and the score is their average, with equal weights.
- **Eligible** means at least **40% of the team's minutes** (team minutes = 40 × games played), so short-sample flukes stay off the list. Early in the season the list still moves a lot.
- **Limits:** box scores can't see much defense beyond steals and blocks, and nothing adjusts for the strength of a player's opponents or teammates, so a star on a weaker team can rate as high as one on a contender.
- **Sorting and shading:** click any heading to sort. Shading on the three metric columns marks how high each ranks among eligible players; the darker the tint, the closer to the top.

**Players table columns:**

| Column | What it means | Better is |
|---|---|---|
| **#** | Rank by the composite **Score** among all eligible D1 players | Lower |
| **Player** | Name, with team logo and team. Click it for the player page. | – |
| **Pos** | Position as ESPN lists it (G, F, C) | – |
| **Min%** | Share of the team's total minutes the player has been on the floor. 75% means about 30 of 40 minutes a game. Eligibility needs 40% or more. | Higher = bigger role |
| **PTS / REB / AST** | Points, rebounds and assists per game | Higher |
| **TS%** | True shooting percentage: scoring efficiency that counts threes as worth more and includes free throws. Around 52–55% is typical for a regular, 60%+ is very good. | Higher |
| **GmSc/40 / Scoring/40 / STL+BLK/40** | The three metrics above | Higher |
| **Score** | The composite: the average of the three z-scores | Higher |

**Player page:** click a player for their rank, score, minutes, per-game and shooting numbers, and each metric's value, rank and z-score. A team page's **Roster** card lists its players by share of minutes, with their rank (– = below 40% of team minutes).

### Games

The **Games** tab shows every scheduled game involving a D1 team, one day at a time. Use **‹ ›** to change the day and **Today** to jump back. Each card shows both teams with their Predictive rank, then:

| Column | What it means |
|---|---|
| **Win %** | Our chance that the team wins. The favorite's name is bold and its bar is blue. |
| **Pred** | Predicted points for each team |
| **Final** | The final score, once the game is over. The winner's score is bold. |

**✓ Pick right / ✗ Pick wrong** shows whether the favorite won. "No prediction" means no prediction was locked in before game day, which covers games from before tracking started and games against non-D1 teams, which have no ratings. The filter shows all games, games with a Top 25 team, close games (the favorite between 40% and 60%) or conference games. The schedule has dates but no tip-off times, so cards say "Scheduled".

**How predictions are made:**
- **Pace:** possessions = the two teams' tempos multiplied, divided by the D1 average tempo.
- **Points:** each team's points = its offense × the opponent's defense ÷ the D1 average, scaled to those possessions. Offense, defense and tempo are the composite's averages (the AdjO, AdjD and Tempo columns).
- **Stretch:** the gap between the two teams is multiplied by **1.5**, keeping their combined total. Early in the season the ratings under-state how lopsided women's games are: across the season's first 1,300 D1 games, real margins ran about 1.5 times the ratings' margins.
- **Home court:** worth **2.6 points**, so the home team gets +1.3 and the visitor −1.3. Nothing is added at neutral sites.
- **Win %:** comes from the predicted margin, assuming the real margin typically misses by about **12 points**.
- **Updates and locking:** games in the next 7 days are predicted, refreshed each morning, and **locked** at 10 AM Eastern on game day (the morning run makes the final one; the backup run leaves that day's games alone, since some tip off at 11). The record counts only locked predictions.

**Where the numbers come from:** `python -m ncaawbb.tools.calibrate` re-predicts every completed D1 game with the current ratings and fits the stretch and home court by least squares; the typical miss is what's left over, plus 15% because those ratings already knew the results. On Dec 1, 2026 it gave a stretch of 1.50, home court 2.6 points and a typical miss of 12.0 points. Re-run it during the season and update `config/weights.yaml`.

**How the win % works:**

The win % answers one question: given the predicted margin, how often does that team actually win? Real games scatter around the prediction. A team predicted to win by 6 sometimes wins by 20 and sometimes loses by 5. Across many games, the real margin misses the predicted one by about **12 points** for a typical game, in a bell-shaped pattern: small misses are common and big ones are rare. About two of every three games finish within 12 points of the predicted margin.

So the win % is the share of that bell curve where the team still comes out ahead:
- **Predicted margin 0:** a coin flip, 50% each.
- **Bigger predicted margin:** the curve shifts further past zero, so the favorite wins more often.
- **The two teams always add up to 100%.**

| Predicted margin | Favorite's win % |
|---|---|
| 0 points | 50% |
| 2 | 57% |
| 4 | 63% |
| 6 | 69% |
| 8 | 75% |
| 10 | 80% |
| 12 | 84% |
| 15 | 89% |
| 20 | 95% |
| 25 | 98% |
| 30+ | 99% or more (shown as ">99%") |

**Worked example:** Team A (offense 108, defense 94, tempo 72) hosts Team B (offense 104, defense 97, tempo 69). Assume D1 averages of 98 points per 100 possessions and a tempo of 70.5.
1. **Possessions:** 72 × 69 ÷ 70.5 = 70.5.
2. **Team A's points:** 108 × 97 ÷ 98 × 70.5 ÷ 100 = 75.3.
3. **Team B's points:** 104 × 94 ÷ 98 × 70.5 ÷ 100 = 70.3.
4. **Stretch:** the 5.0-point gap × 1.5 = 7.6, around the same 145.6 total: 76.6 to 69.0.
5. **Home court:** +1.3 for Team A and −1.3 for Team B: **77.9 to 67.7**, a 10.2-point margin.
6. **Win %:** with a 12-point typical miss, Team A wins about **80%** of the time and Team B about **20%**. The card shows a predicted score of 78–68 (rounded).

**What the win % does and doesn't mean:**
- **An 80% favorite is supposed to lose 1 time in 5.** An upset doesn't mean the prediction was wrong. Only a pattern over many games does.
- **The calibration table checks the percentages.** In the "Are the win percentages honest?" table, if 80–90% favorites win about 85% of the time, the percentages are honest. If they win much more often, the 12-point spread is too wide. If they win much less often, it's too narrow.
- **It covers only what the ratings know.** Injuries, suspensions, rest and travel aren't included, and early-season ratings still lean on preseason expectations.

**Record (tiles at the top):**
- **Picks right, season / Last 7 days:** how often the favorite won. Women's games have more mismatches than men's, so expect this to run higher than the men's 70–75%.
- **Avg miss, margin:** average points between the predicted and actual margin.
- **Avg miss, total:** average points between the predicted and actual combined score.
- **Are the win percentages honest?** Open it to see the predictions grouped by the favorite's win %. When we say 70–80%, the favorite should win about 75% of the time.

The record starts on the day predictions began; there's no back-filled history. On each **team page**, the game log has a **Pred** column with the team's win % and predicted score. Played games show ✓ or ✗.

The settings (`home_court`, `margin_sd`, `margin_scale`) are in `config/weights.yaml` under `predictions`.

### Header badges

The badges under the title show each source's status on the latest run:
- **OK** (green dot): downloaded today.
- **Stale** (amber dot): today's download failed, so the last good data (up to 3 days old) is in use.
- **Failed** (red dot): no usable data.
- **Not yet this season** (hollow dot): the source still shows last season, e.g. the NCAA's NET before early December.
- **Uploaded** (blue dot): the source ran on a Torvik file you uploaded by hand (see *Uploading Torvik's files by hand*). Hover the badge for the upload date.
- **(backup)** after OK: the source ran on another fallback today, such as ESPN's scores. Hover the badge for which one.

**Uploading Torvik's files by hand:** download Torvik's two women's files in a browser and upload them to `data/manual/` on GitHub; the upload starts an update that uses them. Step-by-step instructions are in [data/manual/README.md](data/manual/README.md). An upload is used straight away for a day, and as a fallback for up to 7 days.

**When Torvik is unreachable:** Torvik sometimes refuses GitHub's servers. Its saved data (up to 3 days old) is used first. With nothing saved, the in-house rating and the team pages switch to **ESPN's scoreboard**, which has scores but no possession counts or box scores. On such a day:
- The in-house rating assumes every game had 70 possessions, so its AdjO, AdjD and AdjEM values run high (the ranks are still sound).
- Columns that only Torvik provides (Tempo, the Torvik and WAB source columns) are hidden, and predictions use the D1 average tempo.
- Team pages say there are no box scores in place of the four factors and season stats; the game log, predictions and players still work.

On a phone the badges fold into one summary line; tap it to expand. Tabs whose data the pipeline hasn't produced (for example Players, if ESPN is unreachable) are hidden.

## Setup

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
```

## Run

```bash
python -m ncaawbb.pipeline                          # download today's data
python -m ncaawbb.pipeline --fixtures tests/fixtures  # offline, from saved files
```

Output (only the history snapshots are committed; the rest is rebuilt each run):
- `site/data/latest.json`: every team's composite ranks, averaged stats, projected seed and each source's numbers.
- `site/data/history/YYYY-MM-DD.json`: a daily snapshot of ranks and the projected field, for trend charts and story cards.
- `site/data/meta.json`: when it ran, each source's status (`ok`, `stale`, `failed` or `not_current`) and the weights used.
- `site/data/team/<team_id>.json`: each team's season stats, four factors, game log and roster (loaded only by its team page).
- `site/data/games.json`: every game with its prediction and the prediction record, for the Games tab.
- `site/data/players.json`: the Top 50 players.
- `site/data/history/predictions.json`: every locked prediction, with the final score once played. It's committed, because it is the record.
- `data/latest/`: the last good data from each source, the schedule file and the player pages. If a download fails, these are reused for up to 3 days.

Composite weights and prediction settings live in `config/weights.yaml`, and the source URLs in `config/sources.yaml`.

## Automation (GitHub Actions)

- **`.github/workflows/update.yml`:** runs daily at 11:17 UTC (about 6:17 AM ET), with a backup run at 16:43 UTC (about 11:43 AM ET) in case GitHub delays or skips the first one, between Nov 1 and Apr 15. Torvik sometimes refuses GitHub's servers for a few minutes (HTTP 403), so a Torvik download refused that way is tried twice more, 2 and then 5 minutes later, before falling back to its saved data. It runs the pipeline, commits the day's history snapshot and deploys `site/` to GitHub Pages. GitHub's Actions cache keeps each source's last good data for the stale-data fallback. Outside the season window it does nothing, and the site keeps the final rankings.
- **Cache-busting:** each deploy gives `app.js` and `styles.css` a new versioned address (`app.js?v=<commit>-<run>`), so a normal reload shows a new deploy instead of a cached copy.
- **Run it by hand:** Actions → *Daily update* → *Run workflow*. A manual run works in the off-season too.
- **`.github/workflows/tests.yml`:** runs the tests on every push.
- **If a run fails** (three or more sources with no data at all; a source running on its saved data doesn't count), GitHub emails you and the previous site stays up.

**One-time setup, after this code is on `main`:**
1. Settings → Pages → *Build and deployment* → Source: **GitHub Actions**.
2. Actions → *Daily update* → *Run workflow* for the first deploy.
3. The site appears at `https://<your-username>.github.io/ncaawbb/`.

No API keys are needed. The season (e.g. 2027 = 2026-27) is worked out from the date, so nothing needs changing next year. When a source shows a new team name, add it to `data/aliases.csv` (see below).

## Preview the dashboard

```bash
python -m ncaawbb.pipeline          # builds site/data first
python -m http.server 8000 -d site
```

Then open http://localhost:8000.

## Tests

```bash
pytest            # offline, uses saved downloads in tests/fixtures (saved Dec 1, 2026)
pytest -m live    # also hits the real websites
```

## Team names

- `data/teams.csv`: the master list of 363 teams: the men's list minus The Citadel and VMI (no D1 women's teams), with the same `team_id` slugs as the men's site. ESPN uses the same team ids for a school's men's and women's teams, so logos and colors carry over. Mascots come from the men's list, so a few schools' women's nicknames may differ. When programs join or leave D1, check the list against Torvik's and Warren Nolan's.
- `data/aliases.csv`: how each source spells each team. Warren Nolan's ELO and polls pages reuse its NET spellings, and the in-house rating uses Torvik's. When a source shows a new name, the pipeline reports it rather than guessing. To get match suggestions, run:

  ```bash
  python -m ncaawbb.tools.seed_aliases <source> <raw file>
  ```

  Then add the confirmed rows to `aliases.csv`.
- `data/conferences.csv`: each source's conference names. The tests use it to catch wrong matches.
