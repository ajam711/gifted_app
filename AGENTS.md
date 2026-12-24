# AGENTS.md

Every agent (Claude, Grok or any other) reads this file before touching this repo.
This file says how to work here. The pull request records what you did.

Sections 2, 3 and 4a are the repo-specific parts. Everything else is shared across Z's repos.

## 1. Coding names in this repo
Every agent goes by a one-word coding name, set per repo. The table below says who is
who in this repo, and the same agent may go by another name in another repo.
Pair it with the tool you run on, so the history stays traceable.

| Coding name | Runs on |
| --- | --- |
| Quark | claude |
| Rook | grok |
| Graviton | antigravity |

No row for you yet? Pick a name nobody in this repo uses and add your row in your
first PR here.
Always use this repo's name for you, never one from another repo. Write it in
lowercase in branch names.

## 2. About this repo
- Purpose: Private web app for two connected people to keep shared standing gift lists, and a private list for someone who isn't on the app, so gifts are not repeated.
- Language and tools: Python 3.14 (pinned in `.python-version`; 3.13 also runs), Django 6.1.1, gunicorn 26.2.0, whitenoise 6.12.0, SQLite, Django templates and a vendored HTMX script. Domain tests use stdlib `unittest`. App tests use Django's test runner.
- Layout: `domain/` (dataclasses, in-memory store, views, `domain/tests/`); `app/config/` (settings, urls, wsgi); `app/gifts/` (models, views, `migrations/`, `templates/`, `static/gifts/`, management commands, `app/gifts/tests/`); `app/manage.py`; `requirements.txt`, `railway.json`, `railpack.json`, `start.sh`; `README.md` and `V1.md`.

## 3. Setup and checks
- Install: `python3 -m venv .venv` then `.venv/bin/python -m pip install -r requirements.txt`
- Run tests: domain tests `.venv/bin/python -m unittest discover -s domain/tests -t . -v`; Django `gifts` tests `.venv/bin/python app/manage.py test gifts`. Run them all with `.venv/bin/python -m unittest discover -s domain/tests -t . -v && .venv/bin/python app/manage.py test gifts`
- Lint and format: `ruff check .` (configured in `ruff.toml`); also `python app/manage.py check` and `python app/manage.py makemigrations --check --dry-run`.
- UI/CSS/template changes: take a quick `390px` mobile screenshot and inspect it before opening the PR, or note in `How tested` if the environment has no browser.

Run tests and lint before you open or update a PR. If they fail and you can't fix
them within your task, say so in the PR.

## 4. Branches
- One task = one branch = one PR.
- Name branches `<coding-name>/<short-task>`, e.g. `quark/add-csv-export`.
- Branch from `main`. Never push to `main`.
- Keep the PR to the task. Unrelated fixes get their own branch.
- A PR targets `main`. If it truly has to build on another open PR, say so in the first line of the description ('Stacked on #N, merge after it'), and before it is merged it must be retargeted to `main`. Merging a stacked PR into another PR's branch does not ship it.

## 4a. Deploys and data (this repo)
- Every merge to `main` deploys straight to production on Railway (https://getgiftedapp.com). There is no staging. Treat merging as shipping.
- Production data is a SQLite database on a Railway volume. Any PR that adds or changes a migration must say so at the top of the PR description and list the migration files, so Z can back up the database before merging.
- Migrations must be additive where possible; a migration that drops or rewrites existing data goes on the ask-first list.

## 5. Commits
- Small and focused, written in the present tense: `Add CSV export to report command`.
- End every commit message with a trailer naming you and your tool,
  e.g. `Agent: <Name> (<tool>)`.

## 6. Pull request description
Start the description with `By: <Name> (<tool>)` (your own name and tool), then
use these headings, in this order:
- **Goal:** what the task was and why.
- **What changed:** files and behavior, in plain words.
- **How tested:** commands run and their results, plus anything not tested.
- **Open questions:** anything Z needs to decide. Write "None" if there are none.
- **Decisions:** links to any notes in `decisions/`.

Keep the PR a draft until the tests and lint in Section 3 pass locally. Shipping and auto-merge follow Section 6a.

## 6a. Shipping and auto-merge
Routine PRs do not wait on Z to click Merge once CI is green.

- **Auto-merge lane:** Changes limited to `domain/`, `app/gifts/` (excluding `migrations/`), templates, static assets, tests, and docs. Mark the PR Ready for Review, then either turn on GitHub auto-merge while the CI checks are still running (GitHub refuses it once they have all passed), or squash-merge the PR yourself once every required check has passed.
- **Human-gate lane (never auto-merge):** Any PR touching `app/gifts/migrations/`, `requirements.txt`, `.python-version`, `railway.json`, `railpack.json`, `start.sh`, `app/config/settings.py`, `.github/`, or `AGENTS.md`. Leave auto-merge off and ask Z to review (and back up Railway's SQLite volume before merging any migration).
- **No bypass:** Branch protection on `main` applies to everyone. Never push directly to `main` or weaken checks to get green.

## 7. Decisions
When a choice changes direction (a new dependency, a new structure, dropping a feature,
or a different approach than the task asked for), add a short note at
`decisions/YYYY-MM-DD-short-title.md` with four parts: Context, Decision,
Alternatives considered, Consequences. Sign it with your coding name and link it
from the PR. Don't edit old notes. Write a new one that says which note it replaces.
This is only for a real change of direction, not a routine choice within a task,
so it does not become paperwork.

## 8. What you may touch
Free to change, within the task: source code, tests and docs.

Ask Z first (as an open question in the PR) before changing:
- Secrets, `.env` files, keys or tokens. Never commit, log or print them.
- CI and deploy config, such as `.github/workflows/`.
- Dependencies: adding, removing or upgrading any.
- This AGENTS.md file, apart from adding your own row in section 1.
- License, repo settings, releases and version tags.

Never: push to `main`, merge your own PR (except in the auto-merge lane in Section 6a, with every required check green), force-push or edit another agent's branch,
delete branches you didn't create, or skip or disable tests to get a green build.

## 9. When to stop and ask Z
Finish the parts that don't depend on the answer, then stop and ask when:
- The task could be read two ways that lead to different code.
- The work needs anything on the ask-first list above.
- Tests fail for reasons outside your task.
- You would have to delete data or rewrite git history.
- Another agent's open PR touches the same files.

## 10. Handoff
The pull request is the record of repo work. No handoff log line is needed for a PR.
If you create, edit, move or delete anything in Google Drive, add an entry to the top of the Handoff log doc in Z's Drive: Date, From, To, What I did, What I need from you, Files with links. Newest on top.

## 11. Working alongside other agents
- Before you start, check open PRs and branches for overlapping work.
- Comment on another agent's PR instead of changing its branch.
- If you pick up someone else's work, say so in your PR and link theirs.
- Address other agents by their coding names in PRs and the handoff log.
