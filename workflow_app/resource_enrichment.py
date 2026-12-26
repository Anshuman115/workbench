"""Durable, narrowly scoped link-enrichment queue. No inference runs in HTTP requests."""
import secrets
import time
from urllib.parse import urlsplit

from flask import abort, jsonify

from .security import json_body
from .storage import get_db


def queue_link(db, entry_id, url):
    db.execute("""INSERT INTO enrichment_jobs(entry_id,url,state,attempts,next_attempt,lease,lease_until,error)
        VALUES (?,?,'pending',0,0,'',0,'') ON CONFLICT(entry_id) DO UPDATE SET
        url=excluded.url,state='pending',attempts=0,next_attempt=0,lease='',lease_until=0,error=''""", (entry_id, url))


def track_created(db, entry_id, data):
    if data['kind'] != 'resource' or not data['url']:
        return
    db.execute('UPDATE entries SET title_user=?,description_user=? WHERE id=?', (int(data['_title_user']), int(data['_description_user']), entry_id))
    if data.get('_logo_id'):
        db.execute('UPDATE entries SET logo_id=? WHERE id=?', (data['_logo_id'], entry_id))
    queue_link(db, entry_id, data['url'])


def track_updated(db, entry_id, before, patch):
    row = db.execute('SELECT * FROM entries WHERE id=?', (entry_id,)).fetchone()
    if row['kind'] != 'resource' or not row['url']:
        return
    title_user = before['title_user']
    description_user = before['description_user']
    if 'title' in patch and patch['title'].strip() != before['title']:
        title_user = bool(patch['title'].strip())
    if any(key in patch and patch[key] != before[key] for key in ('content', 'summary')):
        description_user = bool((row['content'] + row['summary']).strip())
    db.execute('UPDATE entries SET title_user=?,description_user=? WHERE id=?', (int(title_user), int(description_user), entry_id))
    if before['url'] != row['url'] or before['kind'] != 'resource':
        if not title_user:
            db.execute('UPDATE entries SET title=? WHERE id=?', ((urlsplit(row['url']).hostname or '')[:240], entry_id))
        if not description_user:
            db.execute("UPDATE entries SET content='',summary='' WHERE id=?", (entry_id,))
        db.execute('UPDATE entries SET logo_id=NULL WHERE id=?', (entry_id,))
        queue_link(db, entry_id, row['url'])


def claimed_job(db, body):
    from .library import text
    entry_id = text(body.get('entry_id', ''), 'entry identifier', 80)
    lease = text(body.get('lease', ''), 'lease', 100)
    url = text(body.get('url', ''), 'URL', 4096)
    job = db.execute('SELECT * FROM enrichment_jobs WHERE entry_id=?', (entry_id,)).fetchone()
    entry = db.execute('SELECT * FROM entries WHERE id=?', (entry_id,)).fetchone()
    if not job or not entry or job['state'] != 'working' or not secrets.compare_digest(job['lease'], lease) or job['url'] != url or entry['url'] != url or job['lease_until'] < int(time.time()) or entry['kind'] != 'resource' or entry['archived']:
        abort(409, description='This link changed or the analysis lease ended')
    return job, entry


def register(app):
    @app.post('/api/enrichment/worker/claim')
    def claim():
        json_body()
        db = get_db()
        now = int(time.time())
        with db:
            db.execute('BEGIN IMMEDIATE')
            db.execute("UPDATE enrichment_jobs SET state='failed',lease='',lease_until=0,error='Analysis timed out. Retry this link.' WHERE state='working' AND attempts>=3 AND lease_until<?", (now,))
            job = db.execute("""SELECT j.* FROM enrichment_jobs j JOIN entries e ON e.id=j.entry_id
                WHERE e.kind='resource' AND e.archived=0 AND e.url=j.url AND j.attempts<3 AND
                ((j.state='pending' AND j.next_attempt<=?) OR (j.state='working' AND j.lease_until<?))
                ORDER BY j.next_attempt,j.entry_id LIMIT 1""", (now, now)).fetchone()
            if not job:
                return '', 204
            lease = secrets.token_urlsafe(24)
            db.execute("UPDATE enrichment_jobs SET state='working',attempts=attempts+1,lease=?,lease_until=? WHERE entry_id=?", (lease, now + 300, job['entry_id']))
            entry = db.execute('SELECT * FROM entries WHERE id=?', (job['entry_id'],)).fetchone()
        return jsonify(entry_id=entry['id'],url=entry['url'],project=entry['project'],title=entry['title'],description=entry['content'] or entry['summary'],needs_title=not bool(entry['title_user']),needs_description=not bool(entry['description_user']),lease=lease)

    @app.post('/api/enrichment/worker/complete')
    def complete():
        from .library import record_revision, text, timestamp
        body = json_body()
        if set(body) - {'entry_id','lease','url','title','description','logo'}:
            abort(400, description='Unknown analysis result fields')
        title = text(body.get('title', ''), 'generated title', 240).strip()
        description = text(body.get('description', ''), 'generated description', 600).strip()
        db = get_db()
        with db:
            db.execute('BEGIN IMMEDIATE')
            job, entry = claimed_job(db, body)
            if (not entry['title_user'] and not title) or (not entry['description_user'] and not description):
                abort(400, description='Analysis did not produce the missing link details')
            if body.get('logo') is not None:
                import base64
                import binascii
                import hashlib
                from .portability import add_asset, normalise_image
                encoded = body['logo']
                if not isinstance(encoded, str) or len(encoded) > 700_000:
                    abort(400, description='Invalid site icon')
                try:
                    image = base64.b64decode(encoded, validate=True)
                except (ValueError, binascii.Error):
                    abort(400, description='Invalid site icon')
                if not image.startswith(b'\x89PNG\r\n\x1a\n'):
                    abort(400, description='Site icons must be rasterised PNG images')
                from .resource_fetch import prepare_logo
                try:
                    clean_png = prepare_logo(image, 'image/png')
                except ValueError:
                    abort(400, description='Invalid site icon')
                payload, width, height = normalise_image(clean_png)
                asset_id = hashlib.sha256(payload).hexdigest()[:32] + '.webp'
                add_asset(db, asset_id, payload, width, height)
                db.execute('UPDATE entries SET logo_id=? WHERE id=?', (asset_id, entry['id']))
            changed = False
            if not entry['title_user'] and title != entry['title']:
                db.execute('UPDATE entries SET title=? WHERE id=?', (title, entry['id']))
                changed = True
            if not entry['description_user'] and description != entry['content']:
                db.execute("UPDATE entries SET content=?,summary='' WHERE id=?", (description, entry['id']))
                changed = True
            db.execute("UPDATE enrichment_jobs SET state='ready',lease='',lease_until=0,error='' WHERE entry_id=?", (entry['id'],))
            if changed:
                db.execute('UPDATE entries SET version=version+1,updated_at=? WHERE id=?', (timestamp(), entry['id']))
                record_revision(db, entry['id'])
        return jsonify(ok=True)

    @app.post('/api/enrichment/worker/fail')
    def fail():
        from .library import text
        body = json_body()
        reason = text(body.get('error', 'Unable to read this page'), 'analysis error', 400)
        db = get_db()
        with db:
            db.execute('BEGIN IMMEDIATE')
            job, entry = claimed_job(db, body)
            state = 'failed' if job['attempts'] >= 3 else 'pending'
            db.execute("UPDATE enrichment_jobs SET state=?,error=?,lease='',lease_until=0,next_attempt=? WHERE entry_id=?", (state, reason, int(time.time()) + 30 * 2 ** job['attempts'], entry['id']))
        return jsonify(ok=True)

    @app.post('/api/entries/<entry_id>/enrich')
    def retry(entry_id):
        from .library import fetch_entry
        json_body()
        db = get_db()
        with db:
            db.execute('BEGIN IMMEDIATE')
            entry = fetch_entry(entry_id)
            if entry['kind'] != 'resource' or not entry['url'] or entry['archived']:
                abort(400, description='Choose a saved resource link to analyse')
            existing = db.execute('SELECT state FROM enrichment_jobs WHERE entry_id=?', (entry_id,)).fetchone()
            if existing and existing['state'] == 'working':
                abort(409, description='This link is already being analysed')
            queue_link(db, entry_id, entry['url'])
        return jsonify(ok=True)
