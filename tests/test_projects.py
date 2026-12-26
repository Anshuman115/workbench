from tests.test_auth import login, make_app
from tests.test_library import auth_client


def test_empty_project_persists_in_dropdown_metadata_after_restart(tmp_path):
    _, client, headers = auth_client(tmp_path)
    saved = client.post('/api/projects', json={'name': 'Interface study'}, headers=headers)
    assert saved.status_code == 201
    assert saved.json['name'] == 'Interface study'
    fresh = make_app(tmp_path).test_client()
    login(fresh)
    meta = fresh.get('/api/meta').json
    assert meta['projects'] == ['Interface study']
    assert meta['project_counts']['Interface study'] == 0


def test_existing_folder_paths_become_one_project_without_losing_entries(tmp_path):
    app, client, headers = auth_client(tmp_path)
    saved = client.post('/api/entries', json={'kind': 'note', 'content': 'Keep this thought'}, headers=headers).json
    from workflow_app.storage import get_db
    with app.app_context():
        db = get_db()
        db.execute("UPDATE entries SET project='Portfolio', folder='Navigation' WHERE id=?", (saved['id'],))
        db.execute("DELETE FROM settings WHERE key='projects_unified_v1'")
        db.commit()
    fresh = make_app(tmp_path).test_client()
    csrf = login(fresh)
    entry = fresh.get('/api/entries/' + saved['id']).json
    assert entry['project'] == 'Portfolio / Navigation'
    assert entry['folder'] == 'Navigation'  # Original source retained for recovery.
    assert entry['content'] == 'Keep this thought'
    assert 'Portfolio / Navigation' in fresh.get('/api/meta').json['projects']
    edited = fresh.patch('/api/entries/' + saved['id'], json={'version': entry['version'], 'content': 'Revised'}, headers={'X-CSRF-Token': csrf})
    assert edited.json['project'] == 'Portfolio / Navigation'
    restarted = make_app(tmp_path).test_client()
    login(restarted)
    assert restarted.get('/api/entries/' + saved['id']).json['project'] == 'Portfolio / Navigation'


def test_projects_are_registered_filtered_and_exported_with_empty_projects(tmp_path):
    _, client, headers = auth_client(tmp_path)
    client.post('/api/projects', json={'name': 'Empty'}, headers=headers)
    saved = client.post('/api/entries', json={'kind': 'note', 'content': 'One thought', 'project': 'Portfolio', 'folder': 'Navigation'}, headers=headers)
    assert saved.status_code == 201
    assert saved.json['project'] == 'Portfolio / Navigation'
    other = client.post('/api/entries', json={'kind': 'note', 'content': 'Other thought', 'project': 'Other'}, headers=headers).json
    assert client.get('/api/entries?project=Portfolio%20%2F%20Navigation').json['total'] == 1
    assert client.get('/api/entries?project=Missing').json['total'] == 0
    meta = client.get('/api/meta').json
    assert set(meta['projects']) == {'Empty', 'Portfolio / Navigation', 'Other'}
    assert meta['project_counts']['Portfolio / Navigation'] == 1
    assert client.post('/api/projects', json={'name': 'empty'}, headers=headers).status_code == 200
    exported = client.get('/api/export').json
    fresh = make_app(tmp_path / 'import').test_client()
    csrf = login(fresh)
    assert fresh.post('/api/import', json=exported, headers={'X-CSRF-Token': csrf}).status_code == 200
    assert set(fresh.get('/api/meta').json['projects']) == set(meta['projects'])
    assert fresh.get('/api/entries/' + saved.json['id']).json['project'] == 'Portfolio / Navigation'
    moved = client.patch('/api/entries/' + saved.json['id'], json={'version': 1, 'project': 'Other'}, headers=headers)
    assert moved.json['project'] == 'Other'
    assert moved.json['folder'] == 'Navigation'


def test_restore_keeps_a_project_move_without_reattaching_the_legacy_folder(tmp_path):
    _, client, headers = auth_client(tmp_path)
    saved = client.post('/api/entries', json={'kind': 'note', 'content': 'Thought', 'project': 'Portfolio', 'folder': 'Navigation'}, headers=headers).json
    url = '/api/entries/' + saved['id']
    moved = client.patch(url, json={'version': 1, 'project': 'Other'}, headers=headers).json
    revision = client.get(url + '/history').json['revisions'][0]
    client.patch(url, json={'version': 2, 'project': 'Third'}, headers=headers)
    restored = client.post(url + '/restore', json={'version': 3, 'revision_id': revision['id']}, headers=headers)
    assert restored.status_code == 200
    assert restored.json['project'] == 'Other'
    assert restored.json['folder'] == 'Navigation'


def test_unified_import_validates_retained_legacy_folder_metadata(tmp_path):
    _, client, headers = auth_client(tmp_path)
    payload = {'format': 'anshuman-workflows', 'version': 1, 'organisation': 'projects', 'projects': ['Do not import on failure'], 'entries': [{'kind': 'note', 'content': 'A thought', 'folder': ['invalid']}], 'collections': []}
    assert client.post('/api/import', json=payload, headers=headers).status_code == 400
    assert client.get('/api/meta').json['projects'] == []


def test_two_workers_can_start_the_project_migration_together(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    import threading
    from workflow_app import storage
    app, client, headers = auth_client(tmp_path)
    saved = client.post('/api/entries', json={'kind': 'note', 'content': 'Keep this'}, headers=headers).json
    with app.app_context():
        db = storage.get_db()
        db.execute("UPDATE entries SET project='Portfolio', folder='Navigation' WHERE id=?", (saved['id'],))
        db.execute("DELETE FROM settings WHERE key='projects_unified_v1'")
        db.commit()
    barrier = threading.Barrier(2)
    original_initialise = storage.initialise
    original_path = storage.project_path
    calls = []
    def simultaneous_initialise(app):
        barrier.wait(timeout=5)
        return original_initialise(app)
    def tracked_path(project, folder):
        import time
        calls.append((project, folder))
        time.sleep(0.05)
        return original_path(project, folder)
    monkeypatch.setattr(storage, 'initialise', simultaneous_initialise)
    monkeypatch.setattr(storage, 'project_path', tracked_path)
    with ThreadPoolExecutor(max_workers=2) as pool:
        apps = list(pool.map(lambda _: make_app(tmp_path), range(2)))
    assert calls == [('Portfolio', 'Navigation')]
    for restarted in apps:
        fresh = restarted.test_client()
        login(fresh)
        assert fresh.get('/api/entries/' + saved['id']).json['project'] == 'Portfolio / Navigation'
