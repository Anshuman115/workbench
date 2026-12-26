from tests.test_resources import worker_setup


def save(client, headers, **fields):
    return client.post('/api/entries',json={'kind':'resource','url':'https://example.com',**fields},headers=headers).json


def identity(job):
    return {key:job[key] for key in ('entry_id','lease','url')}


def test_worker_credential_cannot_access_the_user_library(tmp_path):
    app, client, headers, worker, wh = worker_setup(tmp_path)
    assert worker.post('/api/enrichment/worker/claim',json={}).status_code == 401
    assert worker.post('/api/enrichment/worker/claim',json={},headers={'Authorization':'Bearer incorrect'}).status_code == 401
    assert client.post('/api/enrichment/worker/claim',json={},headers=headers).status_code == 401
    assert worker.get('/api/entries',headers=wh).status_code == 401
    assert worker.get('/api/export',headers=wh).status_code == 401
    assert worker.post('/api/enrichment/worker/claim',json={},headers={**wh,'Origin':'https://untrusted.example'}).status_code == 403


def test_owner_edits_during_analysis_are_never_overwritten(tmp_path):
    _, client, headers, worker, wh = worker_setup(tmp_path)
    entry = save(client,headers)
    job = worker.post('/api/enrichment/worker/claim',json={},headers=wh).json
    edit = client.patch('/api/entries/'+entry['id'],json={'version':entry['version'],'title':'My chosen title','content':'My deliberately written description.'},headers=headers)
    assert edit.status_code == 200
    result = worker.post('/api/enrichment/worker/complete',json={**identity(job),'title':'Generated title','description':'Generated description.'},headers=wh)
    assert result.status_code == 200
    after = client.get('/api/entries/'+entry['id']).json
    assert after['title']=='My chosen title' and after['description']=='My deliberately written description.'
    assert after['version']==edit.json['version']


def test_changing_url_invalidates_a_running_analysis(tmp_path):
    _, client, headers, worker, wh = worker_setup(tmp_path)
    entry = save(client,headers)
    job = worker.post('/api/enrichment/worker/claim',json={},headers=wh).json
    edit = client.patch('/api/entries/'+entry['id'],json={'version':entry['version'],'url':'https://github.com/another/repo'},headers=headers)
    assert edit.status_code == 200
    assert worker.post('/api/enrichment/worker/complete',json={**identity(job),'title':'Old link title','description':'Old link details.'},headers=wh).status_code == 409
    new = worker.post('/api/enrichment/worker/claim',json={},headers=wh).json
    assert new['url']=='https://github.com/another/repo' and new['lease']!=job['lease']
    assert client.get('/api/entries/'+entry['id']).json['title']!='Old link title'


def test_failed_analysis_is_bounded_and_can_be_retried(tmp_path):
    from workflow_app.storage import get_db
    app, client, headers, worker, wh = worker_setup(tmp_path)
    entry = save(client,headers,title='Keep my title')
    for attempt in range(3):
        job=worker.post('/api/enrichment/worker/claim',json={},headers=wh).json
        assert job and not job['needs_title'] and job['needs_description']
        assert worker.post('/api/enrichment/worker/fail',json={**identity(job),'error':'Page unavailable'},headers=wh).status_code==200
        with app.app_context(), get_db() as db:
            db.execute('UPDATE enrichment_jobs SET next_attempt=0 WHERE entry_id=?',(entry['id'],))
    after=client.get('/api/entries/'+entry['id']).json
    assert after['enrichment_state']=='failed' and after['title']=='Keep my title' and not after['description']
    assert worker.post('/api/enrichment/worker/claim',json={},headers=wh).status_code==204
    assert client.post('/api/entries/'+entry['id']+'/enrich',json={},headers=headers).status_code==200
    assert worker.post('/api/enrichment/worker/claim',json={},headers=wh).status_code==200


def test_final_crashed_lease_becomes_retryable_failure(tmp_path):
    from workflow_app.storage import get_db
    app, client, headers, worker, wh = worker_setup(tmp_path)
    entry=save(client,headers)
    worker.post('/api/enrichment/worker/claim',json={},headers=wh)
    with app.app_context(), get_db() as db:
        db.execute('UPDATE enrichment_jobs SET attempts=3,lease_until=0 WHERE entry_id=?',(entry['id'],))
    assert worker.post('/api/enrichment/worker/claim',json={},headers=wh).status_code==204
    assert client.get('/api/entries/'+entry['id']).json['enrichment_state']=='failed'


def test_queued_analysis_survives_app_restart(tmp_path):
    from workflow_app import create_app
    app, client, headers, _, wh = worker_setup(tmp_path)
    entry=save(client,headers)
    other=create_app(dict(app.config))
    claim=other.test_client().post('/api/enrichment/worker/claim',json={},headers=wh)
    assert claim.status_code==200 and claim.json['entry_id']==entry['id']
