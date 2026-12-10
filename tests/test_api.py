def test_health(client):
    assert client.get('/health').json()['status']=='ok'
def test_profile_create_and_read(client):
    response=client.put('/api/v1/profile',json={'firstName':'Ada','headline':'Engineer'})
    assert response.status_code==200
    assert response.json()['firstName']=='Ada'
    assert client.get('/api/v1/profile').json()['completeness']>=20
def test_career_record_crud_and_owner(client):
    created=client.post('/api/v1/resources/career-records',json={'category':'skill','title':'Python','description':'Backend development'})
    assert created.status_code==201
    item_id=created.json()['id']
    assert client.get(f'/api/v1/resources/career-records/{item_id}').status_code==200
    assert client.patch(f'/api/v1/resources/career-records/{item_id}',json={'title':'Python 3'}).json()['title']=='Python 3'
    assert client.delete(f'/api/v1/resources/career-records/{item_id}').status_code==204
    assert client.get(f'/api/v1/resources/career-records/{item_id}').status_code==404
def test_truthguard_and_matching_rules():
    from app.services.truthguard import validate_claims
    from app.services.job_matching import analyze_job
    result=validate_claims('Increased revenue by 40%. Led a team of 5.')
    assert len(result['findings'])>=2
    match=analyze_job('Python SQL FastAPI','Python developer with SQL experience',['Python','SQL','FastAPI'])
    assert match['score']==round(200/3,1)
def test_resume_export(client):
    resume=client.post('/api/v1/resources/resumes',json={'name':'Test Resume'}).json()
    section=client.post('/api/v1/resources/resume-sections',json={'resume_id':resume['id'],'section_type':'summary','heading':'Summary','content':{'text':'Backend engineer'}})
    assert section.status_code==201
    response=client.get(f"/api/v1/resumes/{resume['id']}/export/docx")
    assert response.status_code==200
    assert response.headers['content-type'].startswith('application/vnd.openxmlformats')
def test_application_status_timeline(client):
    app_row=client.post('/api/v1/resources/applications',json={'job_title':'Engineer','company':'Example'}).json()
    response=client.patch(f"/api/v1/applications/{app_row['id']}/status",json={'status':'applied'})
    assert response.status_code==200 and response.json()['status']=='applied'
    assert len(client.get(f"/api/v1/applications/{app_row['id']}/timeline").json())==1
def test_child_resource_parent_ownership(client):
    from app.models.entities import User
    # Unknown parent IDs are never accepted, preventing an IDOR-style child attachment.
    response=client.post('/api/v1/resources/resume-sections',json={'resumeId':'00000000-0000-0000-0000-000000000001','sectionType':'summary','heading':'Summary'})
    assert response.status_code==404

def test_portfolio_private_by_default(client):
    portfolio=client.post('/api/v1/resources/portfolios',json={'title':'Private','slug':'private-one'}).json()
    assert client.get('/api/v1/public/portfolios/private-one').status_code==404

def test_resume_pdf_export(client):
    resume=client.post('/api/v1/resources/resumes',json={'name':'PDF Resume'}).json()
    client.post('/api/v1/resources/resume-sections',json={'resumeId':resume['id'],'sectionType':'summary','heading':'Summary','content':{'text':'A professional summary'}})
    response=client.get(f"/api/v1/resumes/{resume['id']}/export/pdf")
    assert response.status_code==200 and response.headers['content-type']=='application/pdf'

def test_supabase_jwt_validation(monkeypatch):
    import time
    import jwt
    from app.auth.dependencies import verify_supabase_token
    from app.core.config import settings

    # Isolate this test from the real Supabase JWKS configuration.
    monkeypatch.setattr(settings, "supabase_jwks_url", None)
    monkeypatch.setattr(
        settings,
        "supabase_jwt_secret",
        "test-secret-test-secret-test-secret-1234567890"
    )
    monkeypatch.setattr(
        settings,
        "supabase_jwt_issuer",
        "https://test.supabase.co/auth/v1"
    )
    monkeypatch.setattr(settings, "supabase_jwt_audience", "authenticated")

    claims = {
        "sub": "supabase-user-123",
        "iss": "https://test.supabase.co/auth/v1",
        "aud": "authenticated",
        "exp": int(time.time()) + 60,
        "email": "jwt@example.com"
    }

    token = jwt.encode(
        claims,
        settings.supabase_jwt_secret,
        algorithm="HS256"
    )

    assert verify_supabase_token(token)["sub"] == "supabase-user-123"

    try:
        verify_supabase_token("not-a-jwt")
        assert False, "Invalid JWT should be rejected"
    except Exception as exc:
        assert getattr(exc, "status_code", None) == 401

def test_dedicated_application_workflow(client):
    created=client.post('/api/v1/applications',json={'title':'Product Engineer','company':'Acme','notes':'Follow up'} )
    assert created.status_code==201
    item=created.json(); assert item['title']=='Product Engineer' and item['status']=='saved'
    assert client.get('/api/v1/applications').json()[0]['id']==item['id']
    updated=client.patch(f"/api/v1/applications/{item['id']}",json={'status':'applied','notes':'Applied today'})
    assert updated.status_code==200 and updated.json()['status']=='applied'
    assert client.get(f"/api/v1/applications/{item['id']}").status_code==200
    assert client.delete(f"/api/v1/applications/{item['id']}").status_code==204

def test_interview_prep_and_mock_workflows(client):
    prep=client.post('/api/v1/interview/preps/generate',json={'role':'Backend Engineer','count':3})
    assert prep.status_code==201 and len(prep.json()['questions'])==3
    prep_id=prep.json()['id']
    assert client.get('/api/v1/interview/preps').json()[0]['id']==prep_id
    assert client.patch(f'/api/v1/interview/preps/{prep_id}',json={'questions':prep.json()['questions']}).status_code==200
    mock=client.post('/api/v1/interview/sessions',json={'role':'Backend Engineer','mode':'mixed','count':2})
    assert mock.status_code==201 and mock.json()['status']=='active'
    sid=mock.json()['id']; question=mock.json()['turns'][0]['questionId']
    answer=client.post(f'/api/v1/interview/sessions/{sid}/answers',json={'questionId':question,'answer':'Situation: I improved the service. Task: own the issue. Action: fixed it. Result: reduced latency.','seconds':60})
    assert answer.status_code==200 and answer.json()['feedback']['score']>0
    assert client.post(f'/api/v1/interview/sessions/{sid}/complete').json()['status']=='complete'

def test_career_roadmap_linkedin_and_portfolio_routes(client):
    item=client.post('/api/v1/career/roadmap',json={'title':'Learn SQL','skill':'SQL','kind':'learn'} )
    assert item.status_code==201 and item.json()['skill']=='SQL'
    assert client.get('/api/v1/career/roadmap').json()[0]['id']==item.json()['id']
    assert client.patch(f"/api/v1/career/roadmap/{item.json()['id']}",json={'status':'doing'}).json()['status']=='doing'
    assert client.get('/api/v1/career/gaps').status_code==200
    saved=client.put('/api/v1/linkedin',json={'headline':'Engineer','about':'Experienced engineer','skills':['Python'],'weeklyPlan':[{'id':'posting-two','title':'Publish two posts','detail':'Share useful work','done':True}]})
    assert saved.status_code==200 and client.get('/api/v1/linkedin').json()['headline']=='Engineer'
    assert client.get('/api/v1/linkedin').json()['weeklyPlan'][0]['done'] is True
    portfolio=client.put('/api/v1/portfolio',json={'slug':'ada-portfolio','title':'Ada Portfolio','about':'Projects'})
    assert portfolio.status_code==200 and portfolio.json()['published'] is False
    assert client.get('/api/v1/portfolio/slug-available?slug=ada-portfolio').json()['available'] is True
    assert client.post('/api/v1/portfolio/publish').json()['published'] is True

def test_cover_letter_crud_versions_and_export(client):
    created=client.post('/api/v1/cover-letters',json={'title':'Backend Engineer','content':'Original letter','tone':'warm','recipient':'Hiring Team'})
    assert created.status_code==201
    letter=created.json(); lid=letter['id']
    assert client.get('/api/v1/cover-letters').json()[0]['id']==lid
    version=client.post(f'/api/v1/cover-letters/{lid}/versions',json={'label':'First draft'})
    assert version.status_code==201 and len(version.json()['versions'])==1
    vid=version.json()['versions'][0]['id']
    client.patch(f'/api/v1/cover-letters/{lid}',json={'content':'Changed letter'})
    restored=client.post(f'/api/v1/cover-letters/{lid}/versions/{vid}/restore')
    assert restored.status_code==200 and restored.json()['content']=='Original letter'
    exported=client.post(f'/api/v1/cover-letters/{lid}/export',json={'format':'pdf'})
    assert exported.status_code==200 and exported.json()['url'].startswith('data:application/pdf;base64,')

def test_job_analyse_route(client):
    response=client.post('/api/v1/jobs/analyse',json={'description':'Python developer with SQL and FastAPI experience'})
    assert response.status_code==200 and 'score' in response.json()


def test_cover_letter_generation_contract_and_persisted_gap_evidence(client):
    generated=client.post('/api/v1/cover-letters/generate',json={'title':'Data Engineer','company':'Acme','tone':'formal'})
    assert generated.status_code==201
    assert isinstance(generated.json().get('content'),str) and 'sources' in generated.json()
    analysis=client.post('/api/v1/jobs/analyse',json={'title':'Data Engineer','company':'Acme','description':'Expert Python, SQL, Kubernetes, and data pipelines required.'})
    assert analysis.status_code==200 and analysis.json().get('requirements')
    gaps=client.get('/api/v1/career/gaps').json()
    assert gaps['analysedApplications']==1
    assert len(gaps['gaps'])>0


def test_resume_import_groups_docx_sections_in_document_order(client):
    from io import BytesIO
    from docx import Document
    doc=Document()
    doc.add_paragraph("Alex Example")
    doc.add_paragraph("Professional Summary")
    doc.add_paragraph("Backend developer with experience building APIs.")
    doc.add_paragraph("Experience")
    table=doc.add_table(rows=1, cols=2)
    table.cell(0,0).text="Software Engineer"
    table.cell(0,1).text="Example Co"
    doc.add_paragraph("Education")
    doc.add_paragraph("BSc Computer Science")
    stream=BytesIO(); doc.save(stream)
    response=client.post('/api/v1/resumes/parse-upload',files={'file':('resume.docx',stream.getvalue(),'application/vnd.openxmlformats-officedocument.wordprocessingml.document')})
    assert response.status_code==200
    sections=response.json()['sections']
    assert [item['heading'] for item in sections]==['Imported content','Professional Summary','Experience','Education']
    assert 'Software Engineer' in sections[2]['text']

def test_resume_studio_ats_reports_are_persisted_and_owned(client):
    text = """Ada Lovelace\nada@example.com | +44 1234567890\nSUMMARY\nSoftware engineer\nEXPERIENCE\nEngineer 2022 - 2024\n- Built Python APIs for 120 users\nEDUCATION\nComputer Science\nSKILLS\nPython FastAPI SQL\n"""
    general = client.post('/api/v1/ats/general', json={'text': text})
    assert general.status_code == 200
    assert 0 <= general.json()['score'] <= 100
    assert general.json()['reportId']
    match = client.post('/api/v1/ats/job-match', json={'resumeText': text, 'jobDescription': 'Python FastAPI AWS cloud engineer'})
    assert match.status_code == 200
    assert 'aws' in match.json()['missingKeywords']
    reports = client.get('/api/v1/ats/reports')
    assert reports.status_code == 200 and len(reports.json()) == 2
    report_id = reports.json()[0]['id']
    assert client.get(f'/api/v1/ats/reports/{report_id}/export').status_code == 200
    assert client.delete(f'/api/v1/ats/reports/{report_id}').status_code == 204


def test_resume_improvement_ai_requires_review_and_truth_guard(client, monkeypatch):
    from app.api.v1.endpoints import ai as ai_endpoint
    async def fake_generate(feature, instruction, facts):
        assert feature == 'resume-improvement'
        assert any('Current resume content' in fact for fact in facts)
        return {'output': {'content': 'Increased revenue by 40%. Built Python services.', 'needsConfirmation': ['Revenue metric']}, 'provider': 'test', 'model': 'test-model', 'inputTokens': 10, 'outputTokens': 8, 'requestId': 'test-request'}
    monkeypatch.setattr(ai_endpoint, 'generate_grounded', fake_generate)
    response = client.post('/api/v1/ai/resume-improvement', json={'instruction': 'Improve summary', 'sourceText': 'Python engineer'})
    assert response.status_code == 200
    body = response.json()
    assert body['reviewRequired'] is True
    assert body['truthGuard']['requiresUserReview'] is True
    assert body['truthGuard']['autoApplied'] is False
    assert any(item['type'] == 'numerical_claim' for item in body['truthGuard']['findings'])


def test_ai_endpoint_rejects_empty_instruction(client):
    response = client.post('/api/v1/ai/resume-tailoring', json={'instruction': ' '})
    assert response.status_code == 422
