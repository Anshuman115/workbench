from tests.test_library import auth_client


def test_resource_list_exposes_the_saved_optional_description(tmp_path):
    _, client, headers = auth_client(tmp_path)
    saved = client.post('/api/entries', json={'kind':'resource', 'url':'https://example.com/typography', 'content':'Useful for reviewing the typography in my app.'}, headers=headers)
    assert saved.status_code == 201
    rows = client.get('/api/entries?kind=resource').json['entries']
    assert rows[0]['description'] == 'Useful for reviewing the typography in my app.'
    assert client.get('/api/entries/' + saved.json['id']).json['content'] == rows[0]['description']


def test_resources_fuzzy_searches_titles_and_descriptions_with_project_filters(tmp_path):
    _, client, headers = auth_client(tmp_path)
    def save(title, description, project=''):
        return client.post('/api/entries', json={'kind':'resource','url':'https://example.com','title':title,'content':description,'project':project}, headers=headers).json
    typography = save('Typography reference', 'Review font pairing and readable interfaces.', 'Portfolio')
    speak = save('human-speak skill', 'Rewrite agent-generated prose for my documentation.', 'Writing')
    save('Unrelated payments', 'Compare transaction settlement records.')
    assert client.get('/api/entries?kind=resource&q=typograpy').json['entries'][0]['id'] == typography['id']
    assert client.get('/api/entries?kind=resource&q=readble%20interfaces').json['entries'][0]['id'] == typography['id']
    assert client.get('/api/entries?kind=resource&q=human%20spek').json['entries'][0]['id'] == speak['id']
    assert client.get('/api/entries?kind=resource&q=font&project=Writing').json['total'] == 0
    assert client.get('/api/entries?kind=resource&q=nothinglikethis').json['total'] == 0
    assert client.get('/api/entries?kind=resource&q=font&project=Portfolio').json['total'] == 1


def test_saved_link_is_claimed_and_enriched_without_a_domain_only_title(tmp_path):
    app, client, headers, worker, worker_headers = worker_setup(tmp_path)
    saved = client.post('/api/entries', json={'kind':'resource','url':'https://github.com/nateherkai/human-speak'}, headers=headers).json
    claim = worker.post('/api/enrichment/worker/claim', json={}, headers=worker_headers)
    assert claim.status_code == 200
    job = claim.json
    assert job['entry_id'] == saved['id'] and job['needs_title'] and job['needs_description']
    assert worker.post('/api/enrichment/worker/claim', json={}, headers=worker_headers).status_code == 204
    complete = worker.post('/api/enrichment/worker/complete', json={'entry_id':job['entry_id'],'lease':job['lease'],'url':job['url'],'title':'human-speak skill','description':'Improve the wording of my agent-generated docs without losing my own voice.'}, headers=worker_headers)
    assert complete.status_code == 200
    enriched = client.get('/api/entries/' + saved['id']).json
    assert enriched['title'] == 'human-speak skill'
    assert enriched['description'].startswith('Improve the wording')
    assert enriched['enrichment_state'] == 'ready'


def worker_setup(tmp_path):
    import json
    import secrets
    from workflow_app.storage import get_db
    app, client, headers = auth_client(tmp_path)
    app.config['ENRICHMENT_TOKEN'] = secrets.token_urlsafe(32)
    with app.app_context(), get_db() as db:
        db.execute("INSERT INTO settings(key,value) VALUES ('model',?)", (json.dumps({'url':'https://ai.example/v1','name':'some-model','key':'secret','about':''}),))
    return app, client, headers, app.test_client(), {'Authorization':'Bearer ' + app.config['ENRICHMENT_TOKEN']}


def test_site_logo_is_cached_as_a_private_image(tmp_path):
    import base64
    import io
    from PIL import Image
    app, client, headers, worker, wh = worker_setup(tmp_path)
    saved = client.post('/api/entries', json={'kind':'resource','url':'https://example.com','title':'My reference','content':'My own useful description.'}, headers=headers).json
    job = worker.post('/api/enrichment/worker/claim', json={}, headers=wh).json
    assert not job['needs_title'] and not job['needs_description']
    buffer = io.BytesIO()
    Image.new('RGB',(32,32),(30,30,30)).save(buffer,format='PNG')
    response = worker.post('/api/enrichment/worker/complete', json={**{k:job[k] for k in ('entry_id','lease','url')},'logo':base64.b64encode(buffer.getvalue()).decode()}, headers=wh)
    assert response.status_code == 200
    enriched = client.get('/api/entries/' + saved['id']).json
    assert enriched['logo_url'] and enriched['logo_url'].startswith('/assets/')
    assert client.get(enriched['logo_url']).status_code == 200
    assert app.test_client().get(enriched['logo_url']).status_code == 401
    assert enriched['title'] == saved['title'] and enriched['content'] == saved['content']
    exported = client.get('/api/export?format=zip')
    _, other, other_headers = auth_client(tmp_path / 'other')
    imported = other.post('/api/import',data={'file':(io.BytesIO(exported.data),'library.zip')},headers=other_headers)
    assert imported.status_code == 200
    restored = other.get('/api/entries/' + saved['id']).json
    assert restored['logo_url'] == enriched['logo_url']
    assert other.get(restored['logo_url']).status_code == 200
