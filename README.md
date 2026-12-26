# Workbench

A private website for one person: save links, notes, prompts and screenshots, and read your agent workflow and skills.

## What it does

- **Library.** Quick capture for a note, link, prompt or tool. Screenshots in a gallery, links grouped by project with fuzzy search, notes in Markdown with a preview.
- **My workflow.** Draws the steps of a skills repository, such as [anshuman-workflows](https://github.com/Anshuman115/anshuman-workflows), as a diagram. Click a step to read its prompt.
- **Skills.** Lists the skills from your other repositories, public or private, so you can read them in one place.
- **One-click capture.** Save the page you are on from Chrome, Android or iPhone. A model picks the type, writes the title and description, and adds tags and a project.
- **Link descriptions.** Optional. A worker reads a saved page and asks a model of your choice for a missing title or description. Text you wrote is never replaced.
- **Safety.** One password, server-side sessions, conflict detection, revision history, a recoverable archive, daily backups, and full JSON or ZIP export and import.

Saved items, images and passwords live in the data folder on your server, never in Git.

## Stack

Python, Flask, Gunicorn, SQLite, plain JavaScript and CSS. No frontend build step, no external fonts and no analytics. Everything runs in Docker Compose:

| Service | What it does |
| --- | --- |
| `app` | The website |
| `backup` | Copies the database and images into the data folder every day at 03:30 UTC |
| `link-worker` | Describes saved links and sorts captured pages. Waits until you choose a model in Settings |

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

## Describe links and sort captures

Open **Settings & backups** and fill in **AI model**: the API address, the model's name and the key. Any service or gateway with an OpenAI-compatible `/chat/completions` API works. **Test and save** asks the model a question first, so a wrong key or name is refused. A change applies to the next page, without a restart.

The text and screenshot of each page you save are sent to the model. One that only reads text still sorts everything from the text.

The address must be reachable from the Docker containers, where `localhost` means the container itself. The key is stored in the database, so it is also in the daily backups, but never in an export. The website does not show it again.

## Save from anywhere

Everything is saved first and sorted afterwards, so a page is never lost if the model fails. Without a model, captures wait in the Inbox for you to sort.

### Chrome on a computer

1. Open `chrome://extensions`, turn on Developer mode, choose **Load unpacked** and pick the `extension` folder of this repository.
2. In Workbench, open **Settings & backups** and create a key under **Capture from other devices**.
3. Paste your Workbench address and the key into the page the extension opened.

Click the extension, or press Alt+Shift+S, on any page. The popup shows where the page went, with **Change** and **Open**. When the model is not sure, the page stays in the Inbox and the popup asks you.

- If you select text first, that text is saved as a prompt or a note.
- To keep a page away from the model, right-click it and choose **Save to Workbench without AI**.

### Android

1. Open Workbench in Chrome, sign in, then choose **Add to Home screen** and **Install** from the menu.
2. On any page, choose **Share** and then **Workbench**.

Sign-in lasts seven days. If it has ended, sign in when asked and the link is saved then.

### iPhone

Create a key named after your phone, as above. Then make a shortcut in the Shortcuts app:

1. Open the shortcut's details and turn on **Show in Share Sheet**. Let it receive **URLs** and **Text**.
2. Add **Get URLs from Input**, using **Shortcut Input**.
3. Add **Get Contents of URL** with the address `https://workbench.example.com/api/capture`. Under **Show More**, set:
   - Method: **POST**
   - Header: `Authorization` with the value `Bearer YOUR-KEY`
   - Request Body: **JSON**, with one text field named `url` that holds the **URLs** from step 2
4. Add **Get Dictionary Value** for the key `title`, then **Show Notification** with that value. An empty notification means the link was not saved.

In Chrome, choose **Share**, then your shortcut.

Links from a phone have no screenshot, so they become tools or resources, never inspirations. They stay in the Inbox after sorting, ready to try on your computer. To take one out, press **Edit** and change its status.

If you lose a device, revoke its key in Settings. A key can only add items and sort what was captured.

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
