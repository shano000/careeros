import io
import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app import career
client=TestClient(app)
SAMPLES=Path(__file__).resolve().parents[1]/'samples'

@pytest.fixture(autouse=True)
def isolated(tmp_path,monkeypatch):
    monkeypatch.setenv('CAREEROS_DB',str(tmp_path/'career.db'))
    monkeypatch.setenv('CAREEROS_OUTPUT',str(tmp_path/'output'))
    monkeypatch.setenv('CAREEROS_AUTOSYNC','0')

def setup():
    source=client.post('/api/career/sources',json={'label':'Resume','kind':'resume','text':(SAMPLES/'resume_sample.txt').read_text()}).json()
    job=client.post('/api/career/jobs',json={'title':'Engineer','employer':'Example','description':(SAMPLES/'jd_sample.txt').read_text(),'compensation':'$100k','deadline':'2026-12-10'}).json()
    return source,job

def build():
    s,j=setup()
    client.post(f"/api/career/sources/{s['id']}/verify",json={'verified':True})
    r=client.post(f"/api/career/jobs/{j['id']}/build",json={'resume_source_id':s['id']})
    assert r.status_code==200,r.text
    return s,j,r.json()

def approve(d):
    return client.post(f"/api/career/drafts/{d['id']}/approve",json={'confirm_facts':True,'confirm_eligibility_review':True,'confirm_edits':True})

def test_unverified_source_blocked():
    s,j=setup()
    assert client.post(f"/api/career/jobs/{j['id']}/build",json={'resume_source_id':s['id']}).status_code==409

def test_full_workflow_persistence_and_exports():
    s,j,d=build()
    assert d['evidence'] and d['source_hashes'][s['id']]==s['sha256']
    base=f"/api/career/drafts/{d['id']}"
    assert client.get(base+'/export/pdf').status_code==409
    assert approve(d).status_code==200
    for fmt,magic in [('docx',b'PK'),('pdf',b'%PDF'),('txt',b'Dana')]:
        r=client.get(base+'/export/'+fmt); assert r.status_code==200; assert r.content.startswith(magic)
    from docx import Document
    doc=Document(io.BytesIO(client.get(base+'/export/docx').content))
    import pdfplumber
    with pdfplumber.open(io.BytesIO(client.get(base+'/export/pdf').content)) as pdf:
        assert 'Dana Rivera' in '\n'.join(p.extract_text() for p in pdf.pages)
    assert 'Dana Rivera' in '\n'.join(p.text for p in doc.paragraphs)
    a=client.post('/api/career/applications',json={'draft_id':d['id']}).json()
    endpoint='/api/career/applications/'+a['id']
    assert client.patch(endpoint,json={'status':'submitted'}).status_code==409
    assert client.patch(endpoint,json={'status':'submitted','confirm_manual_submission':True}).status_code==200
    # Fresh client/database connections retain data.
    assert TestClient(app).get('/api/career/applications').json()[0]['history'][-1]['action']=='submitted'
    assert client.get(base).json()['history'][-1]['action']=='export'

def test_edits_revoke_approval_and_require_confirmation():
    s,j,d=build(); assert approve(d).status_code==200
    d['doc']['skills'].append('Invented Quantum Credential')
    base=f"/api/career/drafts/{d['id']}"
    assert client.put(base,json={'doc':d['doc']}).status_code==200
    assert client.get(base+'/export/docx').status_code==409
    assert 'Invented Quantum Credential' in client.get(base+'/review').json()['unsupported_or_reworded']
    assert client.post(base+'/approve',json={'confirm_facts':True,'confirm_eligibility_review':True}).status_code==409

def test_verification_revocation_blocks_export():
    s,j,d=build(); approve(d)
    client.post(f"/api/career/sources/{s['id']}/verify",json={'verified':False})
    assert client.get(f"/api/career/drafts/{d['id']}/export/pdf").status_code==409

def test_url_import_rejects_private_and_unknown_hosts():
    for url in ['http://127.0.0.1/admin','https://example.com/job','https://jobs.lever.co.evil.test/a/b','file:///etc/passwd']:
        assert client.post('/api/career/jobs/public-url',json={'url':url}).status_code==400

def test_upload_and_empty_source():
    r=client.post('/api/career/sources/upload?kind=linkedin',files={'file':('Skills.csv',b'Name\nPython','text/csv')})
    assert r.status_code==200 and r.json()['verified'] is False
    assert client.post('/api/career/sources',json={'kind':'resume','label':'Empty','text':'  '}).status_code==400

def test_public_api_import(monkeypatch):
    import httpx
    transport=httpx.MockTransport(lambda request:httpx.Response(200,json={'title':'Developer','content':'<p>Requirements:</p><p>Python required and SQL experience.</p>'}))
    original=httpx.Client
    monkeypatch.setattr(httpx,'Client',lambda **kwargs:original(transport=transport,**kwargs))
    r=client.post('/api/career/jobs/public-url',json={'url':'https://job-boards.greenhouse.io/example/jobs/123'})
    assert r.status_code==200 and 'Python required' in r.json()['description']

def test_changed_company_is_flagged():
    _,_,d=build()
    d['doc']['experience'][0]['company']='Invented Employer XYZ'
    base=f"/api/career/drafts/{d['id']}"
    client.put(base,json={'doc':d['doc']})
    assert 'Invented Employer XYZ' in client.get(base+'/review').json()['unsupported_or_reworded']

def test_proposal_uses_evidence_quotes():
    s,j=setup()
    client.post(f"/api/career/sources/{s['id']}/verify",json={'verified':True})
    r=client.post(f"/api/career/jobs/{j['id']}/build",json={'resume_source_id':s['id'],'document_type':'proposal'})
    assert r.status_code==200
    d=r.json()
    assert d['document_type']=='proposal' and d['doc']['extras']
    for quote in d['doc']['extras'][1]['items']:
        assert quote.split(' [Source:')[0] in s['text']
    assert approve(d).status_code==200
    assert client.get(f"/api/career/drafts/{d['id']}/export/docx").status_code==200


MULTI = """Pat Lee
Austin, TX | pat@example.com

Experience
Software Developer | Acme Apps | Jan 2022 - Present
- Built React and TypeScript interfaces backed by PostgreSQL
- Wrote SQL migrations and REST APIs for booking workflows
- Organized the team holiday party

Chairman of the Board | Lee Ventures | Jan 2020 - Present
- Built a React dashboard on PostgreSQL for investor reporting

Lifeguard | City Pool | Jun 2015 - Aug 2016
- Supervised swimmers and maintained pool safety

Education
B.S. Computer Science, State University, 2021
"""
JD = "Full Stack Developer. Required: React, TypeScript, PostgreSQL, SQL. Build booking workflow features and REST APIs."

def tailored(kind='resume', extra=None):
    s=client.post('/api/career/sources',json={'label':'Base','kind':kind,'text':MULTI}).json()
    client.post(f"/api/career/sources/{s['id']}/verify",json={'verified':True})
    ids=[]
    if extra:
        e=client.post('/api/career/sources',json={'label':'Portfolio','kind':'portfolio','text':extra}).json()
        client.post(f"/api/career/sources/{e['id']}/verify",json={'verified':True}); ids=[e['id']]
    j=client.post('/api/career/jobs',json={'title':'Full Stack Developer','employer':'Fulfillment Co','description':JD}).json()
    r=client.post(f"/api/career/jobs/{j['id']}/build",json={'resume_source_id':s['id'],'evidence_source_ids':ids})
    assert r.status_code==200,r.text
    return r.json()

def test_only_relevant_roles_kept_and_bullets_trimmed():
    d=tailored()
    companies=[r['company'] for r in d['doc']['experience']]
    assert 'Acme Apps' in companies and 'Lee Ventures' in companies
    assert not any('City Pool' in (r['company'],r['title']) for r in d['doc']['experience'])
    assert [{r['company'],r['title']} for r in d['tailoring']['dropped_roles']]==[{'Lifeguard','City Pool'}]
    acme=next(r for r in d['doc']['experience'] if r['company']=='Acme Apps')
    assert all('holiday' not in b for b in acme['bullets'])
    # Nothing new was written: every kept bullet is verbatim from the source.
    for r in d['doc']['experience']:
        for b in r['bullets']: assert b in MULTI

def test_linkedin_can_be_base_and_titles_parse():
    d=tailored(kind='linkedin')
    titles={r['company']:r['title'] for r in d['doc']['experience']}
    assert titles['Lee Ventures']=='Chairman of the Board'

def test_projects_cited_verbatim_from_supporting_source():
    portfolio="Monolith storefront: React and TypeScript checkout with PostgreSQL inventory sync and booking workflows.\nLikes hiking."
    d=tailored(extra=portfolio)
    sec=[x for x in d['doc']['extras'] if x['key']=='projects']
    assert sec and all(i in portfolio for i in sec[0]['items'])
    assert not any('hiking' in i for i in sec[0]['items'])
    q=client.get(f"/api/career/drafts/{d['id']}/review").json()
    assert not any('Monolith' in t for t in q['unsupported_or_reworded'])

def test_export_named_and_saved(tmp_path):
    d=tailored()
    approve(d)
    r=client.get(f"/api/career/drafts/{d['id']}/export/pdf")
    assert r.status_code==200
    assert 'Pat_Lee_Fulfillment_Co_Full_Stack_Developer.pdf' in r.headers['content-disposition']
    assert (tmp_path/'output'/'Pat_Lee_Fulfillment_Co_Full_Stack_Developer'/'Pat_Lee_Fulfillment_Co_Full_Stack_Developer.pdf').exists()

def test_no_wildcard_cors():
    r=client.get('/api/career/sources',headers={'Origin':'https://evil.example'})
    assert 'access-control-allow-origin' not in r.headers


def test_draft_measured_against_resumeiq_standards():
    d=tailored()
    st=d['standards']
    assert st['before']['total']==st['after']['total']==9
    # Tailoring must never score below the untailored resume.
    assert st['after']['score']>=st['before']['score']
    q=client.get(f"/api/career/drafts/{d['id']}/review").json()
    assert q['standards']['after']['met']>=st['before']['met']
    assert all({'label','ok','fix'}<=set(c) for c in q['standards']['after']['standards'])

def test_target_role_named_and_not_flagged():
    d=tailored()
    assert d['doc']['headline'].startswith('Full Stack Developer')
    role=next(c for c in d['standards']['after']['standards'] if c['id']=='role')
    assert role['ok']
    q=client.get(f"/api/career/drafts/{d['id']}/review").json()
    assert not any('Full Stack Developer ·' in t for t in q['unsupported_or_reworded'])

def test_apply_fix_rewords_bullet_and_clears_approval():
    d=tailored(); approve(d)
    bullet=next(b for r in d['doc']['experience'] for b in r['bullets'])
    r=client.post(f"/api/career/drafts/{d['id']}/fix",json={'original':bullet,'proposed':'Built booking workflows used by 40 teams'})
    assert r.status_code==200 and r.json()['approved_hash'] is None
    assert any('40 teams' in b for x in r.json()['doc']['experience'] for b in x['bullets'])
    q=client.get(f"/api/career/drafts/{d['id']}/review").json()
    assert any('40 teams' in t for t in q['unsupported_or_reworded'])
    assert client.post(f"/api/career/drafts/{d['id']}/fix",json={'original':bullet,'proposed':'Built [what] for [who]'}).status_code==400
    r=client.post(f"/api/career/drafts/{d['id']}/fix",json={'add_skill':'GraphQL'})
    assert 'GraphQL' in r.json()['doc']['skills']

def test_rendered_resume_parses_back():
    from app import document,pipeline
    d=tailored()
    text=document.to_text(document.render_lines(document.ResumeDoc(**d['doc'])))
    assert '(Jan 2022 – Present)' in text
    exp=pipeline.analyze_text(text,JD,'Full Stack Developer').resume.experience
    assert [(e.company,e.start) for e in exp][0]==('Acme Apps','2022-01')


def test_guidelines_harvard_linkedin_resumeio():
    from app import guidelines, document, export
    d=tailored()
    g=d['standards']['after']['guidelines']
    ids={r['id']:r for r in g['rules']}
    assert {'contact','length','margins','font','entries','order','verbs','pronouns','results'}<=set(ids)
    assert all(r['sources'] for r in g['rules']) and g['sources']
    assert ids['length']['ok'] and ids['margins']['ok'] and ids['font']['ok'] and ids['order']['ok']
    assert all(t['margins_in']>=0.75 and 10<=t['body_size']<=12 for t in export.TEMPLATES.values())
    bad=document.ResumeDoc(name='A B',summary='Hi',experience=[document.DocExperience(title='Dev',company='X',start='2020-01',bullets=['I was tasked with stuff','Responsible for the the website'])])
    r={x['id']:x for x in guidelines.check(bad)}
    assert not r['contact']['ok'] and not r['verbs']['ok'] and not r['pronouns']['ok'] and not r['entries']['ok'] and not r['consistent']['ok']


def test_cover_letter_grounded_checked_and_gated():
    d=tailored()
    r=client.post(f"/api/career/jobs/{d['job_id']}/letter",json={'draft_id':d['id']})
    assert r.status_code==200; l=r.json()
    body=' '.join(l['doc']['paragraphs'])
    assert 'Full Stack Developer' in body and l['doc']['employer'] in body
    assert any(b.rstrip('.')[1:] in body for x in d['doc']['experience'] for b in x['bullets'])
    q=client.get(f"/api/career/letters/{l['id']}/review").json()
    ids={x['id']:x for x in q['checks']['rules']}
    assert ids['length']['ok'] and ids['opening']['ok'] and ids['closing']['ok'] and not ids['why_them']['ok']
    assert q['added_text']==[]
    assert client.get(f"/api/career/letters/{l['id']}/export/pdf").status_code==409
    doc=dict(l['doc']); doc['paragraphs']=['I want to join because of your [mission].']+doc['paragraphs'][1:]
    client.put(f"/api/career/letters/{l['id']}",json={'doc':doc})
    q=client.get(f"/api/career/letters/{l['id']}/review").json()
    assert q['added_text'] and client.post(f"/api/career/letters/{l['id']}/approve",json={'facts_true':True,'added_text_true':True}).status_code==409
    doc['paragraphs'][0]='I am applying for the Full Stack Developer role at '+doc['employer']+' because your booking tools serve small businesses.'
    client.put(f"/api/career/letters/{l['id']}",json={'doc':doc})
    assert client.post(f"/api/career/letters/{l['id']}/approve",json={'facts_true':True}).status_code==409
    assert client.post(f"/api/career/letters/{l['id']}/approve",json={'facts_true':True,'added_text_true':True}).status_code==200
    for fmt in ('pdf','docx','txt'):
        e=client.get(f"/api/career/letters/{l['id']}/export/{fmt}")
        assert e.status_code==200 and 'Cover_Letter' in e.headers['content-disposition']


def test_unistudio_cv_from_vault_with_checks_and_exports():
    from app import unistudio as u
    assert client.post('/api/uni/build',json={}).status_code==409
    s0=client.post('/api/career/sources',json={'label':'Base','kind':'resume','text':MULTI}).json()
    client.post(f"/api/career/sources/{s0['id']}/verify",json={'verified':True})
    r=client.post('/api/uni/build',json={'target':'PhD program'})
    assert r.status_code==200; cv=r.json()['doc']
    keys=[s['key'] for s in cv['sections'] if s['entries'] or s['items'] or s['pubs']]
    assert keys[0]=='education'
    doc=u.CVDoc(**cv)
    doc.references=[u.Ref(name=f'Dr. R{i}',title='Professor',org='State University',email=f'r{i}@x.edu') for i in range(3)]
    doc.sections[3].pubs.append(u.Pub(authors='Lee, Ana; Kim, Bo',year='2024',title='A study',venue='Journal X'))
    q=client.post('/api/uni/render',json={'doc':doc.model_dump()}).json()
    ids={x['id']:x for x in q['checks']['rules']}
    assert ids['edu_first']['ok'] and ids['references']['ok'] and ids['header']['ok'] and ids['citations']['ok']
    assert u.to_text(doc).rstrip().split('\n\n')[-1].startswith('REFERENCES')
    for f in ('pdf','docx','txt'):
        e=client.post(f'/api/uni/export/{f}',json={'doc':doc.model_dump()})
        assert e.status_code==200 and 'Academic_CV' in e.headers['content-disposition']
    assert u.cite(u.Pub(authors='Lee, Ana; Kim, Bo',year='2024',title='T',venue='J'),'IEEE').startswith('A. Lee and B. Kim, “T,”')


def test_profile_updates_merge_into_base():
    from app import sync
    base="Sam Doe\nsam@x.com\n\nSkills\nPython, SQL\n\nExperience\nDeveloper | Acme | Austin, TX | Jan 2022 - Present\n- Built APIs\n\nEducation\nB.S. Computer Science, State University, 2021\n"
    ups=[dict(type='skill',text='Go, SQL',title='',org='',location='',start='',end='',role=''),
         dict(type='achievement',role='Developer | Acme',text='Cut page load time by 40%',title='',org='',location='',start='',end=''),
         dict(type='role',title='Lab Assistant',org='State University',location='Austin, TX',start='Jan 2020',end='Dec 2020',text='Ran 12 experiments',role=''),
         dict(type='certification',title='AWS Cloud Practitioner',org='Amazon',start='2024',text='',location='',end='',role=''),
         dict(type='role_detail',role='Developer | Acme',location='Remote',start='Feb 2022',end='',text='',title='',org=''),
         dict(type='project',title='Mite detector',text='Built an Android classifier with 75% accuracy.',org='',location='',start='',end='',role='')]
    out=sync.compose(base,ups)
    assert 'Python, SQL, Go' in out and out.count('SQL')==1
    assert '- Built APIs\n- Cut page load time by 40%' in out
    assert 'Lab Assistant | State University | Austin, TX | Jan 2020 - Dec 2020\n- Ran 12 experiments' in out
    assert 'Developer | Acme | Remote | Feb 2022 - Present' in out
    assert 'AWS Cloud Practitioner, Amazon 2024' in out and 'Projects\n- Mite detector: Built an Android classifier' in out

def test_sync_rebuilds_untouched_and_flags_touched():
    from app import sync
    d1=tailored()
    client.post('/api/applications'.replace('/api','/api/career'),json={'draft_id':d1['id']})
    l=client.post(f"/api/career/jobs/{d1['job_id']}/letter",json={'draft_id':d1['id']}).json()
    assert client.post('/api/career/updates',json={'type':'skill','text':'Kubernetes'}).status_code==409
    assert client.post('/api/career/updates',json={'type':'skill','text':'GraphQL','confirmed':True}).status_code==200
    sync.run_sync('test')
    d=client.get(f"/api/career/drafts/{d1['id']}").json()
    assert any(h['action']=='synced_with_vault' for h in d['history'])
    derived=[s for s in client.get('/api/career/sources').json() if s.get('derived')]
    assert len(derived)==1 and 'GraphQL' in derived[0]['text'] and d['source_ids'][0]==derived[0]['id']
    assert client.get(f"/api/career/letters/{l['id']}").json()['history'][-1]['action']=='synced_with_vault'
    # user edits are never overwritten
    approve(d)
    client.post('/api/career/updates',json={'type':'skill','text':'Rust','confirmed':True})
    sync.run_sync('test 2')
    d2=client.get(f"/api/career/drafts/{d1['id']}").json()
    assert d2['stale'] and d2['approved_hash']
    r=client.post(f"/api/career/drafts/{d1['id']}/rebuild").json()
    assert not r.get('stale') and r['approved_hash'] is None
    p=client.get('/api/career/path').json()
    assert p['tracks'] and p['aligned'] and p['summary']
    assert {'name','strength','shown','missing','jobs'}<=set(p['tracks'][0])


def test_profiles_isolated_locked_and_state_saved(tmp_path, monkeypatch):
    monkeypatch.delenv('CAREEROS_DB', raising=False)
    monkeypatch.setenv('CAREEROS_HOME', str(tmp_path/'home'))
    c=TestClient(app)
    r=c.get('/api/accounts').json()
    assert len(r['profiles'])==1 and r['active']['id']=='default'
    s=c.post('/api/career/sources',json={'label':'Base','kind':'resume','text':MULTI}).json()
    c.post(f"/api/career/sources/{s['id']}/verify",json={'verified':True})
    # second profile copies the vault but not jobs; protected by a passcode
    p=c.post('/api/accounts',json={'name':'Researcher me','role':'Academic','passcode':'1234','copy_vault':True}).json()
    assert p['copied']==1 and p['profile']['active']
    assert [x['label'] for x in c.get('/api/career/sources').json()]==['Base']
    c.post('/api/career/jobs',json={'title':'RA','employer':'Lab','description':'Research assistant role using Python and statistics.'})
    assert len(c.get('/api/career/jobs').json())==1
    c.put('/api/accounts/state',json={'data':{'step':'path','job_id':'x'}})
    # a fresh browser must pick a profile; the locked one needs its passcode
    b=TestClient(app)
    assert b.get('/api/career/jobs').status_code==401
    assert b.post(f"/api/accounts/{p['profile']['id']}/open",json={'passcode':'nope'}).status_code==403
    assert b.post(f"/api/accounts/{p['profile']['id']}/open",json={'passcode':'1234'}).status_code==200
    assert b.get('/api/accounts/state').json()['data']['step']=='path'
    assert b.post('/api/accounts/default/open',json={}).status_code==200
    assert b.get('/api/career/jobs').json()==[]
    assert b.get('/api/accounts/state').json()['data']=={}
    # removal is recoverable and needs the exact name
    assert b.post(f"/api/accounts/{p['profile']['id']}/delete",json={'confirm_name':'x','passcode':'1234'}).status_code==409
    r=b.post(f"/api/accounts/{p['profile']['id']}/delete",json={'confirm_name':'Researcher me','passcode':'1234'}).json()
    assert r['ok'] and (Path(r['kept_at'])/'careeros.sqlite3').exists()

def test_resumeiq_session_survives_restart(tmp_path, monkeypatch):
    from app import main
    sid=client.post('/api/analyze/text',json={'resume_text':(SAMPLES/'resume_sample.txt').read_text(),'jd_text':(SAMPLES/'jd_sample.txt').read_text()}).json()['session_id']
    main.SESSIONS.clear()
    r=client.get(f'/api/session/{sid}')
    assert r.status_code==200 and r.json()['session_id']==sid


def test_appearance_background_avatar_music_and_origin(tmp_path, monkeypatch):
    from PIL import Image
    monkeypatch.setenv('CAREEROS_HOME', str(tmp_path/'home'))
    a=client.get('/api/appearance').json()
    assert a['prefs']['scene']=='paper' and a['background'] is None
    r=client.put('/api/appearance',json={'prefs':{'scene':'dusk','accent':'#8a4fd8','bg':{'kind':'preset','preset':'nebula'},'layout':{'/career':{'p-path#0':[['trackCard'],['addCard']]}}}}).json()
    assert r['prefs']['bg']['preset']=='nebula' and r['prefs']['bg']['glass']==82 and r['prefs']['layout']['/career']
    assert client.put('/api/appearance',json={'prefs':{'accent':'red;}'}}).status_code==400
    buf=io.BytesIO();Image.new('RGB',(3000,1800),(30,60,90)).save(buf,'PNG')
    r=client.post('/api/appearance/background',files={'file':('bg.png',buf.getvalue(),'image/png')}).json()
    assert r['background']
    img=Image.open(io.BytesIO(client.get('/api/appearance/background').content));assert img.format=='JPEG' and max(img.size)<=2880
    assert client.post('/api/appearance/background',files={'file':('x.png',b'not an image','image/png')}).status_code==400
    buf=io.BytesIO();Image.new('RGB',(800,500),(200,40,90)).save(buf,'JPEG')
    p=client.post('/api/accounts/avatar',files={'file':('me.jpg',buf.getvalue(),'image/jpeg')}).json()
    assert p['avatar'] and Image.open(io.BytesIO(client.get('/api/accounts/default/avatar').content)).size==(320,320)
    p=client.patch('/api/accounts/default',json={'tagline':'Ship small, ship daily','color':'#0f8a5f'}).json()
    assert p['tagline']=='Ship small, ship daily' and p['color']=='#0f8a5f'
    # music links become official embeds only
    e=client.post('/api/music/embed',json={'link':'https://open.spotify.com/playlist/37i9dQZF1DWZeKCadgRdKQ?si=abc'}).json()
    assert e['embed'].startswith('https://open.spotify.com/embed/playlist/37i9dQZF1DWZeKCadgRdKQ')
    assert 'youtube-nocookie.com/embed/videoseries?list=' in client.post('/api/music/embed',json={'link':'https://music.youtube.com/playlist?list=PLx0sYbCqOb8TBPRdmBHs5Iftvv9TPboYG'}).json()['embed']
    assert client.post('/api/music/embed',json={'link':'https://evil.example.com/embed/x'}).status_code==400
    assert 'open.spotify.com/embed/playlist' in client.get('/player',params={'link':'https://open.spotify.com/playlist/37i9dQZF1DWZeKCadgRdKQ'}).text
    # other websites can't change local data
    assert client.put('/api/appearance',json={'prefs':{}},headers={'Origin':'https://evil.example.com'}).status_code==403
    assert client.put('/api/appearance',json={'prefs':{}},headers={'Origin':'http://127.0.0.1:8000'}).status_code==200
