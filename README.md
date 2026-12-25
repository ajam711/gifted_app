# Gifted

Private web app for two connected people, who can also keep a private list for someone who isn't on the app. Shared standing lists, owner reactions, partner claims, and a given-item history so gifts are not repeated. Either person on the app can add to their own list or to a list they can shop. The list owner must never observe claims on their own items — not in the UI, not in payloads, not in counts, not in response size.

Product contract: [V1.md](V1.md). Read that before writing code.

## Status

Domain layer is in `domain/` (dataclasses, in-memory store, tests). The Django app is in `app/`: session login, Home doors and badges, My list / Their list, Add item, edit an item you added, owner react and "got it elsewhere", partner claim / unclaim / give (a confirmed hand-over that moves the gift to the owner's Received list), against SQLite. A person on the app can also keep a private list for someone with no login — gifts they give that person, and gifts they got from them, which are recorded on the keeper's own list. Important dates (birthdays and one-off events) are added, edited, and deleted on My list and on a list you can shop. Deploys to Railway (below). Home badges are "N need you" (suggestions waiting on your list) and the next important date of someone they are connected to ("Birthday in 12 days").

## Setup

Python 3.14. Dependencies go in a project venv (not system Python, not Homebrew Django — there isn't a formula).

```
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app/manage.py migrate
.venv/bin/python app/manage.py bootstrap_pair \
  --first-username sam --first-name Sam --first-email sam@example.com \
  --second-username kit --second-name Kit --second-email kit@example.com
.venv/bin/python app/manage.py runserver
```

Use the two real people's details. The command prompts for each password; `--first-password` / `--second-password` skip the prompt (handy for scripts, but they end up in shell history). Re-running with the same two usernames updates names, emails and passwords. It connects that pair and leaves any other connection in place, including a list kept for someone who isn't on the app.

A keeper renames someone they keep a list for on that person's list. Someone with a login renames themselves on Settings. Either change updates `Person.name` only. Gifts already recorded keep the name that was written down; a gift tied to that person shows the old name beside the new one (`Sam (now Samantha)`). When the person has a login, `User.first_name` is updated too. Admin at `/admin/` can still edit a name. Admin needs a staff account: `.venv/bin/python app/manage.py createsuperuser`.

Log in with either username. Add-item URLs are `/my-list/add/` and `/their-list/add/` — the list is the screen you opened, not a picker.

## Deploy on Railway

Railway builds from GitHub and redeploys on every push to `main`. `railway.json` tells it to run `start.sh`, which applies migrations, collects static files and starts gunicorn. The SQLite file lives on a Railway volume so it survives deploys.

One-time setup in the Railway dashboard:

1. **New Project → Deploy from GitHub repo →** this repo, branch `main`. Railway reads `requirements.txt` and `.python-version`.
2. **Add a volume** to the service with mount path `/data`.
3. **Variables** on the service:
   - `DJANGO_DEBUG` = `0`
   - `DJANGO_SECRET_KEY` = a long random string. Make one with `python3 -c "import secrets; print(secrets.token_urlsafe(50))"`. Never commit it.
   - `DJANGO_DB_PATH` = `/data/db.sqlite3`
4. **Settings → Networking → Generate Domain.** The app allows that domain automatically (`RAILWAY_PUBLIC_DOMAIN`). For a custom domain later, also set `DJANGO_ALLOWED_HOSTS` to it.
5. **Deploy.** The logs should end with migrations applied and `Listening at: http://0.0.0.0:…`.
6. **Create the two accounts** on the running service, once. Install the Railway CLI, run `railway link` in this repo, then `railway ssh` and the commands below. Use the full path to Python, because plain `python` isn't found in that shell:
   ```
   cd /app/app
   /app/.venv/bin/python manage.py bootstrap_pair \
     --first-username … --first-name … --first-email … \
     --second-username … --second-name … --second-email …
   /app/.venv/bin/python manage.py createsuperuser   # optional: you, for /admin/
   ```
   It prompts for each password. Send each tester their username and password privately.

After that, pushing to `main` deploys. Each deploy takes the app down for a few seconds while the volume moves to the new copy.

If the build fails on Python 3.14, change `.python-version` to `3.13`; the app also runs on 3.13.

To run production settings locally: `DJANGO_DEBUG=0 DJANGO_SECRET_KEY=local-test DJANGO_ALLOWED_HOSTS=localhost PORT=8000 sh start.sh`, then open http://localhost:8000 in Chrome or Firefox (cookies are https-only, which those browsers allow on localhost).

## Backups

Every night after 08:00 UTC the running app copies its database, checks the copy and uploads it to a private Cloudflare R2 bucket, outside Railway. A failed copy is tried again every hour. Why it works this way: [decisions/2026-12-24-nightly-backups.md](decisions/2026-12-24-nightly-backups.md).

It is off until the settings below are on the Railway service. Without them the app runs as normal and the log says `Backups are off`.

### One-time setup

In the [Cloudflare dashboard](https://dash.cloudflare.com):

1. **Turn on R2.** Create or sign in to an account, open **Storage & databases → R2 → Overview** and complete the checkout. The first 10 GB are free.
2. **Create a bucket.** Its name can have lowercase letters, numbers and hyphens. It is private from the start, and a copy holds everyone's lists and secret claims, so leave **Custom Domains** and **Public Development URL** off in its settings.
3. **Lock the copies.** In the bucket's **Settings → Bucket lock rules**, add a rule with no prefix that keeps files for **30 days**. The app's key can't change this rule, so nobody holding only that key can delete or replace a copy from the last 30 days.
4. **Clear old daily copies.** In **Settings → Object Lifecycle Rules**, add a rule for the prefix `daily/` that deletes files after **90 days**. The app also keeps one copy a month under `monthly/`, and no rule deletes those.
5. **Make the app's key.** On the R2 page, under **Account Details**, select **Manage** next to **API Tokens** and create an account API token with **Object Read & Write**, limited to this one bucket. Its secret is shown only once.

Then, on the Railway service's **Variables** tab, add these and deploy. Never commit them or send them to anyone:

| Variable | Value |
| --- | --- |
| `BACKUP_S3_ENDPOINT` | `https://<Cloudflare account ID>.r2.cloudflarestorage.com` |
| `BACKUP_S3_BUCKET` | the bucket's name |
| `BACKUP_S3_REGION` | `auto` |
| `BACKUP_S3_KEY_ID` | the token's Access Key ID |
| `BACKUP_S3_SECRET` | the token's Secret Access Key |

**Seal** the last one from its three-dot menu, so Railway never shows it again.

The first copy is made as that deploy starts. The Railway log then shows `Backup saved: …, integrity ok.` A line that starts with `Backup problem` means a copy failed, and says why. To make a copy by hand at any time, run `railway ssh`, then `cd /app/app && /app/.venv/bin/python -m gifts.backup run`.

Any other S3-compatible service works by changing only these settings.

### Test a copy

Do this once after setup. It never touches the live app.

1. Download a copy from the bucket in the Cloudflare dashboard.
2. In this repo's `app` folder, run `python3 -m gifts.backup check <the file>`. It needs Python 3.11 or later and nothing else.
3. To see the lists in it, use the project venv: `gunzip -k <the file>`, then `DJANGO_DB_PATH=<the unpacked file> ../.venv/bin/python manage.py runserver`, and log in at http://localhost:8000 as usual.
4. Delete the downloaded files.

### Restore

1. Download the copy you want and check it, as above.
2. Put it on the volume: `railway volume files upload <the file> /restore.sqlite3.gz`
3. Run `railway ssh`, then `cd /app/app && /app/.venv/bin/python -m gifts.backup restore /data/restore.sqlite3.gz`. The data it replaces is kept next to the database as `before-restore-….sqlite3`.
4. Redeploy, so migrations run. Look at the lists, then delete `restore.sqlite3.gz` and the `before-restore` file from the volume.

## Autofill from a link

Pasting a link on the add or edit form asks the server to read that page (`app/gifts/link_lookup.py`). It uses the product data shops publish for search engines, then Open Graph tags. Some shops refuse, and then the form says so and is filled in by hand. Prices are only taken in US dollars.

The server opens addresses people type, so it only opens public https addresses, checks every redirect, and stops after six seconds. To see what it finds, from the `app` folder:

```
python3 -m gifts.link_lookup https://shop.example/gift https://shop.example/another
```

It needs Python 3.11 or later and nothing else. A shop may answer your computer and refuse the server, or the other way round. To ask from the server, run `railway ssh`, then `cd /app/app && /app/.venv/bin/python -m gifts.link_lookup <the link>`.

## Tests

```
.venv/bin/python -m unittest discover -s domain/tests -t . -v
.venv/bin/python app/manage.py test gifts
```

## Layout

```
gift-app/
  V1.md
  README.md
  domain/          # dataclasses + in-memory store + tests
  app/             # Django project (config + gifts)
  decisions/       # why something changed direction
```

## How this will be developed

1. Domain + tests first — tables, derived states, viewer projections, mutation rules, secrecy invariants.
2. One vertical slice end to end: add item (Django + templates + HTMX + SQLite).
3. Deploy early (Fly.io / Render / Railway) with two operator-created accounts.

## Stack

Python 3.14. Django + Django templates + HTMX (Alpine only if a control needs client-only state). SQLite. Session cookies, not JWT. Tailwind or plain CSS — no frontend build step. Two accounts created in Django admin; no signup flow.

Rejected for V1: FastAPI (later rewrite if the goal is API-first Python), React (résumé-shaped complexity; HTML/API will not care later), Go (second implementation of the same domain, not a second V1 backend).

## Not adding for now

This is today's thinking, not a permanent no. Anything here may be added later if it turns out to be the right direction, and that is Z's call. If you think an item is worth adding, raise it with Z. Don't rule it out because it is on this list, and don't build it until Z says yes.

The secrecy rule in [V1.md](V1.md) doesn't loosen. Whatever gets added, the list owner must never observe claims on their own items.

- Groups, Secret Santa
- In-app checkout or payments (outbound links only)
- React / Vue / Svelte SPA
- Go backend
- Public signup, email verification, password reset
- A `List` table, a `Claim` table, a `Reaction` table, or a stored `status` column on items
