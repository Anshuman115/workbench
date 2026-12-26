# Workbench

A private website for one person: save links, notes, prompts and screenshots, and read your agent workflow and skills.

## What it does

- **Library.** Quick capture for a note, link, prompt or tool. Screenshots in a gallery, links grouped by project with fuzzy search, notes in Markdown with a preview.
- **My workflow.** Draws the steps of a skills repository, such as [anshuman-workflows](https://github.com/Anshuman115/anshuman-workflows), as a diagram. Click a step to read its prompt.
- **Skills.** Lists the skills from your other repositories, public or private, so you can read them in one place.
- **Link descriptions.** Optional. A worker reads a saved page and asks a model of your choice for a missing title or description. Text you wrote is never replaced.
- **Safety.** One password, server-side sessions, conflict detection, revision history, a recoverable archive, daily backups, and full JSON or ZIP export and import.

Saved items, images and passwords live in the data folder on your server, never in Git.

## Stack

Python, Flask, Gunicorn, SQLite, plain JavaScript and CSS. No frontend build step, no external fonts and no analytics. Everything runs in Docker Compose:

| Service | What it does |
| --- | --- |
| `app` | The website |
| `backup` | Copies the database and images into the data folder every day at 03:30 UTC |
| `link-worker` | Describes saved links. Off unless you turn it on |

`DESIGN.md` says how the interface should look and behave.

## Run it

1. Copy `.env.example` to `.env`, fill it in, and create the data folder it names.
2. Build it and create the first password. The command writes the password to a file in the data folder:

   ```sh
   docker compose build app
   docker compose run --rm app python -m workflow_app.manage init \
     --state-dir /var/lib/workbench --credential-file /var/lib/workbench/first-password.txt
   ```

3. Start it with `docker compose up -d --wait`. It listens on `127.0.0.1` only, so put an HTTPS proxy or tunnel in front of it.
4. Sign in, change the password in Settings and delete the password file.

Back up at any time with `docker compose exec app python -m workflow_app.backup_job`. Backups stay on the same server, so copy them somewhere else too.

## Show your skills

Set `WORKFLOW_SKILL_REPOS` to one or more Git addresses. Each repository keeps its skills in `skills/<name>/SKILL.md` or `skills/<group>/<name>/SKILL.md`, and each group becomes a heading. The repository with a `workflow.json` in its top folder is drawn on My workflow, together with the Markdown files in its `rules/` folder: rules that the workflow copies into each project. The others are listed on Skills.

The website shows its last copy at once and checks for changes each time you open either page, so a push shows up within a few seconds. It never writes to them: change the files in Git. For a private repository, use its SSH address and a [read-only deploy key](https://docs.github.com/en/authentication/connecting-to-github-with-ssh/managing-deploy-keys).

## Describe links

Set `COMPOSE_PROFILES=links` and the model settings in `.env`. Any service with an OpenAI-compatible chat API works. The text of each page you save is sent to it.

## Tests

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
```

`sh scripts/verify.sh` also runs the tests in Docker and checks that the live site refuses visitors who are not signed in. The `scripts/verify_*_browser.py` scripts test the interface in Chromium.

## Credits

[IBM Plex Sans](licenses/IBM-Plex-OFL.txt) and [Lucide](licenses/Lucide.txt) icons, under their own licences.

## License

[MIT](LICENSE)
