import pathlib
import sys
from datetime import date, timedelta

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))

import pytest
from fastapi.testclient import TestClient

from app import ai_local, assistant
from app.main import app

SAMPLES = pathlib.Path(__file__).parent.parent / 'samples'


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('CAREEROS_DB', str(tmp_path / 'c.db'))
    return TestClient(app)


def _tracked(client, deadline=''):
    s = client.post('/api/career/sources', json={'label': 'Resume', 'kind': 'resume', 'text': (SAMPLES / 'resume_sample.txt').read_text()}).json()
    client.post(f"/api/career/sources/{s['id']}/verify", json={'verified': True})
    j = client.post('/api/career/jobs', json={'title': 'Senior Backend Engineer', 'employer': 'Acme', 'deadline': deadline,
                                              'description': (SAMPLES / 'jd_sample.txt').read_text()}).json()
    d = client.post(f"/api/career/jobs/{j['id']}/build", json={'resume_source_id': s['id']}).json()
    return client.post('/api/career/applications', json={'draft_id': d['id']}).json(), d, j


def test_parse_when():
    t = date(2026, 11, 26)  # Thursday
    assert assistant.parse_when('remind me tomorrow', t) == '2026-11-27'
    assert assistant.parse_when('in 2 weeks', t) == '2026-12-10'
    assert assistant.parse_when('on monday at 3pm', t) == '2026-11-30T15:00'
    assert assistant.parse_when('dec 3', t) == '2026-12-03'
    assert assistant.parse_when('2027-01-05', t) == '2027-01-05'
    assert assistant.parse_when('sometime', t) is None


def test_guess_kind():
    assert assistant.guess_kind('https://github.com/someone') == 'github'
    assert assistant.guess_kind('https://boards.greenhouse.io/acme/jobs/1') == 'job'
    assert assistant.guess_kind('https://acme.com/careers/123-analyst') == 'job'
    assert assistant.guess_kind('https://www.linkedin.com/in/x') == 'linkedin'
    assert assistant.guess_kind('https://janedoe.dev') == 'website'


def test_tracking_is_idempotent_and_deadline_reminders(client):
    due = (date.today() + timedelta(days=10)).isoformat()
    a, d, j = _tracked(client, due)
    again = client.post('/api/career/applications', json={'draft_id': d['id']}).json()
    assert again['id'] == a['id']
    rems = client.get('/api/career/reminders').json()['reminders']
    titles = [r['title'] for r in rems if r.get('app_id') == a['id']]
    assert any(t.startswith('Deadline in 3 days') for t in titles)
    assert any(t.startswith('Application deadline:') for t in titles)


def test_details_status_and_followups(client):
    a, d, j = _tracked(client)
    r = client.patch(f"/api/career/applications/{a['id']}/details", json={'deadline': 'not a date'})
    assert r.status_code == 400
    iv = (date.today() + timedelta(days=5)).isoformat() + 'T14:30'
    a = client.patch(f"/api/career/applications/{a['id']}/details",
                     json={'interview_at': iv, 'contact': 'Recruiter Sam', 'next_step': 'Send portfolio', 'priority': 'high'}).json()
    assert a['contact'] == 'Recruiter Sam' and a['history'][-1]['action'] == 'details'
    rems = client.get('/api/career/reminders').json()['reminders']
    assert any(r['title'].startswith('Interview:') and r['due'] == iv for r in rems)
    # submitting needs an approved resume
    assert client.patch(f"/api/career/applications/{a['id']}", json={'status': 'submitted', 'confirm_manual_submission': True}).status_code == 409
    # later statuses exist and closing an application closes its reminders
    assert client.patch(f"/api/career/applications/{a['id']}", json={'status': 'rejected'}).status_code == 200
    open_for_app = [r for r in client.get('/api/career/reminders').json()['reminders'] if r.get('app_id') == a['id']]
    assert open_for_app == []


def test_custom_reminder_crud_and_ics(client):
    r = client.post('/api/career/reminders', json={'title': 'Email Dr. Lee', 'due': '2026-12-01T10:00'}).json()
    assert client.patch(f"/api/career/reminders/{r['id']}", json={'snooze_days': 1}).json()['snoozed_until']
    ics = client.get('/api/career/reminders.ics')
    assert ics.status_code == 200 and 'BEGIN:VEVENT' in ics.text and 'Email Dr. Lee' in ics.text
    assert client.patch(f"/api/career/reminders/{r['id']}", json={'done': True}).json()['done']
    assert client.delete(f"/api/career/reminders/{r['id']}").json() == {'deleted': True}
    assert client.post('/api/career/reminders', json={'title': 'x', 'due': 'whenever'}).status_code in (400, 422)


def test_chat_actions(client):
    a, d, j = _tracked(client)
    acts = assistant.detect_actions('can you tailor my resume for the Senior Backend Engineer role at Acme')
    assert acts and acts[0]['type'] == 'open_draft'
    acts = assistant.detect_actions('remind me to follow up with Acme on monday at 9am')
    assert acts[0]['type'] == 'reminder' and acts[0]['due'].endswith('T09:00') and acts[0]['title'] == 'Follow up with Acme'
    acts = assistant.detect_actions('here is one https://boards.greenhouse.io/acme/jobs/123')
    assert [x['type'] for x in acts] == ['import_job', 'import_tailor']


def test_chat_action_sets_reminder(client):
    r = client.post('/api/career/ai/act', json={'type': 'reminder', 'title': 'Practice STAR stories', 'due': '2026-12-02'})
    assert r.status_code == 200
    assert any(x['title'] == 'Practice STAR stories' for x in client.get('/api/career/reminders').json()['reminders'])


def test_fetch_refuses_private_addresses():
    for url in ('http://127.0.0.1:8000/api/career/sources', 'http://localhost/', 'http://169.254.169.254/latest', 'http://192.168.1.1/'):
        with pytest.raises(ai_local.FetchError):
            ai_local.fetch_source(url)
    assert ai_local.fetch_source('https://www.linkedin.com/in/someone')['needs_upload']


def test_grounding_guard():
    resume = 'Built APIs in Python and Kubernetes. Cut costs 20%.\nB.S. Computer Science'
    assert assistant.ai._grounded('- Maintained Python APIs on Kubernetes', resume, '')[0]
    assert not assistant.ai._grounded('Cut costs 35%', resume, '')[0]
    assert not assistant.ai._grounded('Built APIs with Splunk', resume, '')[0]


def test_ai_offline_is_a_clear_error(client, monkeypatch):
    monkeypatch.setattr(ai_local, 'OLLAMA_URL', 'http://127.0.0.1:9')
    a, d, j = _tracked(client)
    r = client.post(f"/api/career/drafts/{d['id']}/ai-fixes")
    assert r.status_code == 503 and 'Ollama' in r.json()['detail']


def test_posted_date_is_not_a_deadline():
    future = (date.today() + timedelta(days=20)).isoformat()
    past = (date.today() - timedelta(days=5)).isoformat()
    assert assistant.trusted_deadline(future, 'Posted 19 November. Great team.') == ''
    assert assistant.trusted_deadline(past, 'Apply by the deadline') == ''
    assert assistant.trusted_deadline(future, 'Applications are due by December 16') == future


def test_weekly_checkin_due_is_stable(client):
    first = [r for r in client.get('/api/career/reminders').json()['reminders'] if r['category'] == 'coach']
    again = [r for r in client.get('/api/career/reminders').json()['reminders'] if r['category'] == 'coach']
    assert len(first) == 1 and first[0]['due'] == again[0]['due'] and first[0]['id'] == again[0]['id']
