<div align="center">

# 🤖 GitHub Discord Bot

[![CI](https://github.com/pero-grubac/git-discord-bot/actions/workflows/ci.yml/badge.svg)](https://github.com/pero-grubac/git-discord-bot/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![discord.py](https://img.shields.io/badge/discord.py-2.7-5865F2?logo=discord&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3.1-000000?logo=flask&logoColor=white)
![Supabase](https://img.shields.io/badge/Supabase-PostgreSQL-3FCF8E?logo=supabase&logoColor=white)
![Render](https://img.shields.io/badge/Render-Deployed-46E3B7?logo=render&logoColor=white)
![Tests](https://img.shields.io/badge/tests-237_passing-2EA44F?logo=pytest&logoColor=white)
![Coverage](https://img.shields.io/badge/coverage-99%25-2EA44F?logo=pytest&logoColor=white)

**GitHub issues, activity reports and notifications, managed from one Discord server with slash commands, buttons and forms.**

<img src="readme_assets/demo.gif" alt="GitHub Discord Bot demo: /help, creating an issue with /add, closing one from the /list menu, a failed CI run, /stats, /streak and /repo-info" width="900">

</div>

---

## 📌 Project Overview

**GitHub Discord Bot** is a personal bot that brings a GitHub account into a Discord server. Issues are opened with a slash command or a form and closed with one click, labels are detected from the title, and every answer comes back as a card with a link to GitHub. The bot counts commits and issues for any period, keeps a commit streak, posts a monthly report and a weekly reminder on its own, and announces what happens on GitHub (issues, pull requests, failed CI runs, releases) through a signed webhook.

It was built for a Human-Computer Interaction course, so the interaction design matters as much as the integration: autocomplete wherever a value can be guessed, buttons and menus instead of typed numbers, a form when there is more to say, one consistent card style with colours that carry meaning, and no message that can break Discord's limits.

---

## ✨ Features

- 🐞 **Issues from Discord**: `/add` opens a GitHub issue, either in one line or through a form with a description field
- ✅ **One-click closing**: a **Close** button on every new issue and a **Close an issue…** menu under `/list`; `/done` still works too
- 🏷️ **Automatic labels**: words such as *crash*, *ne radi*, *add* or *readme* in the title add `bug`, `enhancement` or `documentation`
- 📄 **Pages instead of cut-off lists**: `/list` and `/stats` get ◀ ▶ buttons when there is more than fits on one card
- 📊 **Activity reports**: commits and issues for the last 7 days, this month or last month, grouped by repository
- 🗓️ **Monthly report** on the 1st of every month and a **weekly reminder** of stale issues every Monday, both at 09:00 in your time zone
- 🔥 **Commit streak** and **most active repository** of the month, counted in your time zone
- 📁 **Repository sync**: `/sync-repos` registers every repository you own, public and private, with its visibility taken from GitHub
- 🔔 **GitHub → Discord**: issues opened or closed on GitHub, pull requests opened or merged, failed CI runs and published releases appear in Discord. Changes made from Discord are not announced a second time
- 🔒 **Owner only**: nobody else on the server can create, close or browse issues, even if they see the commands

### 🎨 Card colours

| Colour | Meaning | Used by |
|--------|---------|---------|
| 🟩 Green | Something was created | new issues and pull requests, `/register`, `/sync-repos`, a running streak |
| 🟪 Purple | Something was closed or merged (GitHub's own colour) | closed issues, merged pull requests |
| 🟦 Blue | A list or a report | `/list`, `/today`, `/stats`, monthly report |
| 🟨 Gold | Worth a look | releases, stale issues, `/top-repo`, a streak of 7+ days |
| ⬜ Grey | Nothing to show | empty lists, a broken streak |
| 🟥 Red | Something went wrong | failed CI runs, every error (with GitHub's own message) |

---

## 💬 Usage

All commands are slash commands on the configured server. `/help` shows them grouped, visible only to you.

### Issues

| Command | Options | What it does |
|---------|---------|--------------|
| `/add` | `repo`, `title`?, `label`? | With a title: opens the issue right away. Without one: opens a form with a title and a description field |
| `/list` | | Open issues by repository, 10 per page, with a menu to close any of them |
| `/done` | `repo`, `issue_number` | Closes the issue on GitHub, then in the database. The number autocompletes from the open issues of that repository |
| `/today` | | Issues created today, open 🔵 or closed ✅ |
| `/stale` | | Open issues older than `STALE_ISSUE_DAYS` (14 by default) |

### Repositories

| Command | Options | What it does |
|---------|---------|--------------|
| `/repos` | | Registered repositories, public and private |
| `/register` | `repo` | Registers one repository after checking that it exists on GitHub |
| `/sync-repos` | | Registers every repository you own that is not registered yet |
| `/repo-info` | `repo` | Language, stars, forks, open issues and last push |

### Activity

| Command | Options | What it does |
|---------|---------|--------------|
| `/stats` | `period`: last 7 days, this month, last month | Commits and issues per repository, with totals, 6 repositories per page |
| `/streak` | | Current streak and the longest one in the last 90 days |
| `/top-repo` | | The repository with the most commits this month |

### Buttons and menus

| Where | Control | What it does |
|-------|---------|--------------|
| New issue card | **✅ Close** | Closes the issue and turns the card purple |
| `/list` | **Close an issue…** | Closes the chosen issue, refreshes the list and posts a closed card |
| `/list` | **◀ 2/3 ▶** | Turns pages; the buttons keep working after the bot restarts |
| `/stats` | **◀ 1/3 ▶** | Turns pages; switched off after 15 minutes |

### Examples

```text
/add  repo: git-discord-bot  title: App crash on start           → labels: bug
/add  repo: portfolio  title: Update README  label: enhancement   → labels: documentation, enhancement
/add  repo: portfolio                                            → form: title + description
/done repo: git-discord-bot  issue_number: #14 App crash on start
/stats period: Last month
```

---

## 🛠️ Tech Stack

| Technology | Usage |
|------------|-------|
| Python 3.12 | Runtime |
| discord.py 2.7 | Slash commands, autocomplete, embeds, buttons, menus, forms, scheduled tasks |
| Flask + Werkzeug | Webhook receiver and `/health` endpoint |
| requests | GitHub REST API client (pagination, timeouts, errors) |
| Supabase (PostgreSQL) | Registered repositories and issues |
| pytest, pytest-asyncio, responses | Tests, async commands, mocked GitHub API |
| Ruff | Linting |
| GitHub Actions | CI: lint and tests |
| Render | Hosting, deploys only after CI passes |

---

## 📁 Project Structure

```
git-discord-bot/
├── main.py                 Bot class, owner check, extension loading, command sync, errors
├── config.py               Settings from the environment, validated at start-up
├── cogs/                   Slash commands, one module per area
│   ├── issues.py           /add /list /done /today
│   ├── repos.py            /repos /register /sync-repos /repo-info
│   ├── stats.py            /stats and the monthly report
│   ├── activity.py         /streak /top-repo
│   ├── reminders.py        /stale, the weekly reminder and the daily database keep-alive
│   ├── help.py             /help
│   ├── webhook.py          GitHub webhook server (Flask, own thread) and its notifications
│   └── common.py           Shared autocomplete
├── core/                   Pure logic, no I/O
│   ├── access.py           Who may use the bot
│   ├── echo.py             Changes made from Discord, so their webhook is not announced twice
│   ├── labels.py           Label detection
│   ├── paging.py           Pages for lists and reports
│   ├── periods.py          Date ranges for reports
│   ├── reports.py          Report model, top repository, commit days
│   └── streaks.py          Streak calculation
├── services/
│   ├── github.py           GitHub REST client
│   ├── storage.py          Supabase tables
│   └── issue_actions.py    Opening and closing issues, shared by commands, buttons and the form
├── ui/
│   ├── embeds.py           Every card the bot sends
│   └── views.py            Buttons, menus, pagers and the issue form
├── tests/                  237 tests, no network needed
├── .github/workflows/ci.yml
├── render.yaml             Render Blueprint
└── pyproject.toml          Ruff, pytest and coverage settings
```

---

## 🚀 Installation

### Prerequisites

- Python 3.12
- A Discord account with a server you manage
- A GitHub account
- A free [Supabase](https://supabase.com) project

### 1. Clone and install

```bash
git clone https://github.com/pero-grubac/git-discord-bot.git
cd git-discord-bot
python -m venv .venv
```

```bash
# Windows (PowerShell)
.venv\Scripts\Activate.ps1
# Linux / macOS
source .venv/bin/activate
```

```bash
pip install -r requirements-dev.txt   # requirements.txt alone is enough to only run the bot
```

### 2. Create the Discord application

1. [discord.com/developers/applications](https://discord.com/developers/applications) → **New Application**
2. **Bot** → **Reset Token** and copy it into `DISCORD_TOKEN`. No privileged intents are needed.
3. **OAuth2 → URL Generator** → scopes `bot` and `applications.commands`, permissions `View Channels`, `Send Messages`, `Embed Links`
4. Open the generated URL and add the bot to your server
5. In Discord turn on **Settings → Advanced → Developer Mode**, then right-click to **Copy ID** of the server and of two channels: one for notifications, one for the monthly report

### 3. Create the GitHub token

A **fine-grained personal access token** with an expiry date, for *All repositories* you own:

| Permission | Access | Needed for |
|------------|--------|------------|
| Metadata | Read | Listing repositories |
| Contents | Read | Commits for stats and streaks |
| Issues | Read and write | `/add`, closing issues, issue stats |

Without **Contents** the token can still read public repositories, so the problem only shows up as `403: Resource not accessible by personal access token` on private ones.

### 4. Create the database

In the Supabase **SQL Editor**:

```sql
create table repos (
  id serial primary key,
  name text not null unique,
  private boolean default false
);

create table issues (
  id serial primary key,
  discord_msg_id text unique,
  repo_name text references repos(name),
  github_issue_number integer not null,
  title text not null,
  labels text[] default '{}',
  status text default 'open' check (status in ('open', 'closed')),
  created_at timestamptz default now(),
  unique (repo_name, github_issue_number)
);
```

<details>
<summary><b>Upgrading an existing database</b></summary>

Issues are now saved by repository and number, so the same issue can arrive from `/add` and from the webhook without a duplicate row. Run once:

```sql
-- 1. Keep only the newest row of any issue that was saved twice
delete from issues a using issues b
where a.repo_name = b.repo_name
  and a.github_issue_number = b.github_issue_number
  and a.id < b.id;

-- 2. One row per issue from now on
alter table issues add constraint issues_repo_number_key unique (repo_name, github_issue_number);

-- 3. Not used by the bot
drop table if exists time_logs;
```

Until step 2 is done the bot still works, a little slower, and logs a reminder.

</details>

### 5. Configure

Copy `.env.example` to `.env` and fill it in:

| Variable | Required | Value |
|----------|:--------:|-------|
| `DISCORD_TOKEN` | ✅ | Bot token from step 2 |
| `SERVER_ID` | ✅ | ID of your Discord server |
| `DISCORD_ISSUE_CHANNEL_ID` | ✅ | Channel for GitHub notifications and the weekly reminder |
| `DISCORD_STATS_CHANNEL_ID` | ✅ | Channel for the monthly report |
| `GITHUB_TOKEN` | ✅ | Token from step 3 |
| `GITHUB_USERNAME` | ✅ | Your GitHub user name |
| `GITHUB_WEBHOOK_SECRET` | ✅ | Any long random string, also used in step 7 |
| `SUPABASE_URL` / `SUPABASE_KEY` | ✅ | **Project Settings → API** in Supabase |
| `OWNER_IDS` | | Discord user IDs allowed to use the bot, comma separated. Default: the server owner only |
| `TIMEZONE` | | For "today", streaks and the scheduled messages, e.g. `Europe/Sarajevo`. Default: `UTC` |
| `STALE_ISSUE_DAYS` | | When an open issue counts as stale. Default: `14` |
| `PORT` | | Port of the webhook server. Default: `5000` |

The bot checks all of them at start-up and lists every missing or invalid one in a single error.

### 6. Run

```bash
python main.py
```

The commands appear on your server within a few seconds. Run `/sync-repos` once to register your repositories.

### 7. GitHub webhook (optional)

For local testing expose port 5000 with `ngrok http 5000`, or use the Render address once deployed.

1. Repository → **Settings → Webhooks → Add webhook**
2. **Payload URL**: `https://<your-host>/webhook`
3. **Content type**: `application/json`
4. **Secret**: the value of `GITHUB_WEBHOOK_SECRET`
5. **Events**: *Let me select individual events* → **Issues**, **Pull requests**, **Releases**, **Workflow runs**

GitHub sends a `ping` first; the bot answers it, so the webhook shows a green tick.

A personal account has no account-wide webhook, so each repository needs its own. With the [GitHub CLI](https://cli.github.com) one loop adds it to every repository you own and skips those that already have it:

```bash
OWNER=your-github-user
URL=https://<your-host>/webhook
SECRET=...   # the value of GITHUB_WEBHOOK_SECRET

for repo in $(gh repo list "$OWNER" --source --no-archived --limit 200 --json name --jq '.[].name'); do
  gh api "repos/$OWNER/$repo/hooks" --jq '.[].config.url' | grep -qxF "$URL" && continue
  gh api "repos/$OWNER/$repo/hooks" -X POST -f name=web -F active=true \
    -f 'events[]=issues' -f 'events[]=pull_request' -f 'events[]=release' -f 'events[]=workflow_run' \
    -f "config[url]=$URL" -f 'config[content_type]=json' -f "config[secret]=$SECRET" --jq '.id'
done
```

Run it again whenever you create a new repository.

### Tests

```bash
pytest                          # 237 tests, a few seconds, no network
pytest --cov                    # with coverage
ruff check .                    # lint
```

---

## ☁️ Deployment

| Part | Host | Configuration |
|------|------|---------------|
| Bot + webhook | Render (web service) | [`render.yaml`](render.yaml) |
| Database | Supabase | Connection values in Render |
| Keep-alive | UptimeRobot | Pings `/health` every 5 minutes |

1. **Render** → *New → Blueprint* → pick this repository. Render reads `render.yaml` and asks for the variables from step 5.
2. Point the GitHub webhook at `https://<service>.onrender.com/webhook`.
3. A free Render service sleeps after 15 minutes without HTTP traffic, which also disconnects the bot. An UptimeRobot HTTP monitor on `/health` every 5 minutes keeps it awake.
4. A free Supabase project is paused after 7 days without a query and has to be resumed by hand. The bot reads one row at start-up and every 24 hours, so this does not happen while it runs.
5. Render's 750 free instance hours a month are shared by the whole workspace and cover one service that is always awake. If another always-on service already uses them, give the bot its own workspace.

### CI/CD

```mermaid
flowchart LR
    PUSH[Push to master] --> F{Only docs,<br/>README, GIF<br/>or .idea?}
    F -- yes --> SKIP[Nothing runs]
    F -- no --> CI[GitHub Actions<br/>Ruff + 237 tests]
    CI -- fail --> STOP[No deploy]
    CI -- pass --> R{Changed files<br/>outside tests/<br/>and .github/?}
    R -- no --> NODEPLOY[No deploy]
    R -- yes --> DEPLOY[Render deploys]
```

- **CI** ([`ci.yml`](.github/workflows/ci.yml)) runs on pushes to `master` and on pull requests, but not when only Markdown, `readme_assets/`, `.idea/`, `.gitignore` or `.env.example` changed. A newer push cancels the run still in progress.
- **CD**: Render waits for CI (`autoDeployTrigger: checksPass`) and ignores commits that only touch tests, workflows or documentation (`buildFilter`), so a README edit never restarts the bot.

---

## 🏗️ Architecture

One Python process runs two things: the Discord bot on the asyncio event loop, and a small Flask server on its own thread for the GitHub webhook. GitHub and Supabase clients are synchronous, so every call goes through `asyncio.to_thread` and the bot keeps answering Discord while it waits.

```mermaid
flowchart LR
    subgraph Discord
        USER[You<br/>commands · buttons · forms]
        CH[Notification and<br/>stats channels]
    end
    subgraph Render["Render (one process)"]
        direction TB
        subgraph Loop["asyncio event loop"]
            CHECK{Owner?}
            COGS[Cogs<br/>issues · repos · stats · activity · reminders]
            VIEWS[ui/views.py<br/>Close · menus · pagers · form]
            TASKS[Scheduled<br/>monthly report · weekly reminder<br/>daily database keep-alive]
        end
        HOOK[Flask thread<br/>/webhook · /health]
        ACT[services/issue_actions.py]
        ECHO[core/echo.py]
        GHC[services/github.py]
        ST[services/storage.py]
    end
    GH[GitHub API]
    DB[(Supabase<br/>PostgreSQL)]

    USER --> CHECK --> COGS & VIEWS
    COGS & VIEWS --> ACT
    ACT -- expect --> ECHO
    ACT -- to_thread --> GHC & ST
    COGS -- to_thread --> GHC & ST
    TASKS --> CH
    GHC --> GH
    ST --> DB
    GH -- "signed webhook<br/>issues · PRs · CI · releases" --> HOOK
    HOOK -- consume --> ECHO
    HOOK --> ST
    HOOK -- run_coroutine_threadsafe --> CH
```

### What happens on `/add`

```mermaid
sequenceDiagram
    autonumber
    actor U as You
    participant D as Discord
    participant C as Issues cog
    participant S as Supabase
    participant G as GitHub

    U->>D: /add repo [title] [label]
    D->>C: interaction (owner checked first)
    alt no title
        C->>D: form: title + description
        U->>D: submit
    end
    C->>S: is the repository registered?
    alt not registered
        C->>D: red card with a hint
    else registered
        Note over C: labels from the title + the chosen one<br/>remember "opened from Discord"
        C->>G: POST /repos/{owner}/{repo}/issues
        G-->>C: issue #14
        C->>S: save issue (by repo + number)
        C->>D: green card + "Open on GitHub" + "Close"
    end
```

### What happens when GitHub calls back

```mermaid
sequenceDiagram
    autonumber
    participant G as GitHub
    participant F as Flask thread
    participant S as Supabase
    participant B as Bot event loop
    participant D as Discord

    G->>F: POST /webhook (X-Hub-Signature-256)
    F->>F: verify HMAC-SHA256, constant time
    alt bad signature
        F-->>G: 401
    else issue opened / closed / reopened
        F->>S: save the issue or its status
        alt the bot made this change a moment ago
            Note over F: already answered in Discord, no second card
        else made on GitHub
            F->>B: run_coroutine_threadsafe(send card)
            B->>D: card in the notification channel
        end
        F-->>G: 200
    else pull request · failed CI run · release
        F->>B: run_coroutine_threadsafe(send card)
        B->>D: card with a link
        F-->>G: 200
    else anything else
        F-->>G: 202, ignored
    end
```

---

## 🧭 Design Decisions

- **Owner only, checked once.** Every command, autocomplete, button and menu goes through the same check. Strangers get a private "not for you" card; autocomplete simply shows them nothing.
- **One server, no global commands.** Commands are synced to the configured server only, so changes show up immediately and nothing is listed twice.
- **Start-up runs once.** Extensions load in `setup_hook`, not in `on_ready`, which Discord fires again after every reconnect.
- **Buttons outlive the bot.** The Close button and the `/list` controls carry their state in their `custom_id` (`issue:close:14:api`, `list:page:2:next`), so they still work on old messages after a restart. Only the `/stats` pager keeps its report in memory, and switches itself off after 15 minutes.
- **A form only when it helps.** `/add` with a title is one line; without one it opens a form, because a description does not fit in a slash option.
- **GitHub first, database second.** An issue is marked closed in the database only after GitHub accepted it, so a failure never leaves the two disagreeing.
- **One card per action.** Before the bot changes something on GitHub it remembers it for five minutes; the webhook that GitHub sends back for it updates the database but posts nothing.
- **Your clock, not the server's.** "Today", streaks and the scheduled messages follow `TIMEZONE`, daylight saving included; GitHub always gets UTC.
- **Pure logic is separated from I/O.** Labels, periods, paging, streaks, reports and access rules live in `core/` and take plain values, which makes them trivial to test.
- **All cards in one module.** `ui/embeds.py` owns colours, wording and Discord's limits (1024 per field, 25 fields, 6000 per embed). Long lists get pages instead of being cut off.
- **Fewer requests.** Repositories whose last push is older than the requested period are skipped, the rest are fetched in parallel, and repository names for autocomplete are cached for a minute.
- **No privileged intents.** The bot only uses slash commands and components, so it does not ask to read message content.
- **Errors are readable.** GitHub's own message is shown to the user ("401: Bad credentials"); anything unexpected is logged and the user gets a short notice. A repository the token may not read (`403`) is left out of `/stats`, `/streak` and `/top-repo` with a warning in the log, instead of failing the whole report.
