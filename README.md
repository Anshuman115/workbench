# Workbench

A private website for one person: save links, notes, prompts and screenshots, and see, read and edit your agent workflow as a diagram.

## What it does

- **Library.** Quick capture for a note, link, prompt or tool. Screenshots in a gallery, links grouped by project with fuzzy search, notes in Markdown with a preview.
- **My workflow.** Draws the steps in [anshuman-workflows](https://github.com/Anshuman115/anshuman-workflows) as a diagram. Read, edit, undo and restore each step's prompt. The files in that repository stay the only copy, and every save is a commit.
- **Link descriptions.** A worker reads a saved page and fills in a missing title or description. Text you wrote is never replaced.
- **Safety.** One password, server-side sessions, conflict detection, revision history, a recoverable archive, daily backups, and full JSON or ZIP export and import.

Saved items, images and passwords live in the data folder on your server, never in Git.

## Stack

Python, Flask, Gunicorn, SQLite, plain JavaScript and CSS, Docker Compose. No frontend build step, no external fonts and no analytics.

| Path | What it is |
| --- | --- |
| `workflow_app/` | The website |
| `scripts/resource_worker.py` | Describes saved links. Runs on the host |
| `scripts/skills_editor.py` | Saves prompt edits to GitHub. Runs on the host |
| `DESIGN.md` | How the interface should look and behave |

## Run it

1. Copy `.env.example` to `.env`, fill it in, and create the folders it names.
2. Build it and create the first password. The command writes the password to a file in the data folder:

   ```sh
   docker compose build app
   docker compose run --rm app python -m workflow_app.manage init \
     --state-dir /var/lib/workbench --credential-file /var/lib/workbench/first-password.txt
   ```

3. Start it with `docker compose up -d --wait`. It listens on `127.0.0.1` only, so put an HTTPS proxy or tunnel in front of it.
4. Sign in, change the password in Settings and delete the password file.

Two helpers run on the host, for example as systemd services:

```sh
# Prompt editing. The checkout needs an upstream branch that this user can push to.
python3 scripts/skills_editor.py --repo /srv/workbench/skills --socket /srv/workbench/skills-socket/editor.sock

# Link descriptions. Uses the Hermes CLI. WORKBENCH_ABOUT_ME tells it what is useful to you.
.venv/bin/python scripts/resource_worker.py --token-file /srv/workbench/worker-token
```

Anyone who can open the socket can change the prompts. The container user must be able to enter the socket folder, so give that folder mode 0755 and its parent folder mode 0700. Anyone who can sign in can change the prompts too, so use a strong password.

Back up with `docker compose exec app python -m workflow_app.backup_job`.

## Tests

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
```

`sh scripts/verify.sh` also runs the tests in Docker and checks that the live site refuses visitors who are not signed in. The `scripts/verify_*_browser.py` scripts test the interface in Chromium.

## Credits

[IBM Plex Sans](licenses/IBM-Plex-OFL.txt) and [Lucide](licenses/Lucide.txt) icons, under their own licences.
