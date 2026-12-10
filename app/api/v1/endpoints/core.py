from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Response
from sqlalchemy.orm import Session
from app.database.session import get_db
from app.auth.dependencies import get_current_user
from app.models.entities import User, Profile, Resume, ResumeSection, ResumeVersion, Claim, CareerRecord, Job, JobAnalysis, Application, ApplicationEvent, StoredFile, Portfolio
from app.services.serialization import serialize
from app.services.truthguard import validate_claims
from app.services.job_matching import analyze_job
from app.services.documents import build_docx, build_pdf, extract_resume_text
from app.storage.service import store_upload, signed_url
from app.core.config import settings
from uuid import UUID
from fastapi.responses import JSONResponse

router=APIRouter(tags=['Account and workflows'])

@router.get('/me/export')
def export_account_data(db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    from app.models.entities import CareerRecord, Resume, Application, Job, CoverLetter, Roadmap, LinkedInDraft, Portfolio
    tables={'profile':db.query(Profile).filter_by(user_id=user.id).first(),'careerRecords':db.query(CareerRecord).filter_by(user_id=user.id).all(),'resumes':db.query(Resume).filter_by(user_id=user.id).all(),'applications':db.query(Application).filter_by(user_id=user.id).all(),'jobs':db.query(Job).filter_by(user_id=user.id).all(),'coverLetters':db.query(CoverLetter).filter_by(user_id=user.id).all(),'roadmaps':db.query(Roadmap).filter_by(user_id=user.id).all(),'linkedinDrafts':db.query(LinkedInDraft).filter_by(user_id=user.id).all(),'portfolios':db.query(Portfolio).filter_by(user_id=user.id).all()}
    return {'user':{'id':str(user.id),'email':user.email},'data':serialize(tables)}
@router.get('/dashboard/stats')
def dashboard_stats(db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    from sqlalchemy import func
    statuses=db.query(Application.status,func.count(Application.id)).filter_by(user_id=user.id).group_by(Application.status).all()
    return {'applicationsTotal':sum(x[1] for x in statuses),'applicationsByStatus':{x[0]:x[1] for x in statuses},'resumeCount':db.query(Resume).filter_by(user_id=user.id).count(),'careerRecordCount':db.query(CareerRecord).filter_by(user_id=user.id).count()}
@router.post('/resumes/parse-upload')
async def parse_resume_upload(file:UploadFile=File(...),user:User=Depends(get_current_user)):
    if not (file.filename or '').lower().endswith(('.pdf','.docx')): raise HTTPException(415,'Only PDF and DOCX resumes are supported')
    content=await file.read(10*1024*1024+1)
    if len(content)>10*1024*1024: raise HTTPException(413,'Resume exceeds 10 MB limit')
    try: text=extract_resume_text(file.filename,content)
    except Exception as exc: raise HTTPException(422,'Resume could not be parsed') from exc
    return {'filename':file.filename,'text':text,'characterCount':len(text),'notice':'Extracted text is unstructured input. Review and confirm every extracted fact before saving.'}
@router.post('/cover-letters/generate',status_code=201)
def generate_cover_letter(payload:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    """Create a review-first draft using only information the user has saved."""
    application=db.query(Application).filter_by(id=payload.get('applicationId'),user_id=user.id).first() if payload.get('applicationId') else None
    if payload.get('applicationId') and not application: raise HTTPException(404,'Application not found')
    resume=db.query(Resume).filter_by(id=payload.get('resumeId'),user_id=user.id).first() if payload.get('resumeId') else None
    if payload.get('resumeId') and not resume: raise HTTPException(404,'Resume not found')
    profile=db.query(Profile).filter_by(user_id=user.id).first()
    name=' '.join(x for x in [profile.first_name,profile.last_name] if x) if profile else ''
    job_title=(payload.get('title') or (application.job_title if application else None) or 'the position').strip()
    company=(payload.get('company') or (application.company if application else None) or 'your organization').strip()
    recipient=str(payload.get('recipient') or 'Hiring Team').strip()[:160]
    records=db.query(CareerRecord).filter_by(user_id=user.id,status='active').order_by(CareerRecord.created_at.desc()).limit(8).all()
    evidence=[]
    for record in records:
        label=record.title or record.position
        detail=record.description or record.organization
        if label: evidence.append(f"{label}"+(f" — {detail}" if detail else ""))
    summary=(profile.summary or '').strip() if profile else ''
    greeting=f"Dear {recipient},"
    opening=f"I am writing to express my interest in the {job_title} opportunity at {company}."
    paragraphs=[opening]
    if summary: paragraphs.append(summary)
    if evidence: paragraphs.append("Relevant experience from my career profile includes: " + "; ".join(evidence[:5]) + ".")
    paragraphs.append("I would welcome the opportunity to discuss how my documented experience and skills align with the needs of this role. I would be pleased to provide further details about the work and outcomes described in my resume.")
    tone=str(payload.get('tone') or 'formal').lower()
    closing="Thank you for your time and consideration."
    if tone=='warm': closing="Thank you for considering my application. I would be glad to speak with you about the role."
    elif tone=='concise': paragraphs=paragraphs[:2]+["I would welcome a conversation about how my experience aligns with this role."]
    content="\n\n".join([greeting,*paragraphs,closing,name]).strip()
    sources=[]
    if profile and (profile.summary or profile.headline): sources.append('saved_profile')
    if evidence: sources.append('saved_career_records')
    if resume: sources.append('selected_resume')
    return {'content':content,'sources':sources,'development':False}
@router.post('/resumes/{resume_id}/restore/{version_id}')
def restore_resume_version(resume_id:str,version_id:str,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    r=db.query(Resume).filter_by(id=resume_id,user_id=user.id).first()
    if not r: raise HTTPException(404,'Resume not found')
    version=db.query(ResumeVersion).filter_by(id=version_id,resume_id=r.id,user_id=user.id).first()
    if not version: raise HTTPException(404,'Resume version not found')
    snapshot=version.snapshot; saved=snapshot.get('resume',{})
    for key,attr in [('name','name'),('title','title'),('description','description'),('data','data'),('templateKey','template_key')]:
        if key in saved: setattr(r,attr,saved[key])
    db.query(ResumeSection).filter_by(resume_id=r.id).delete()
    for sec in snapshot.get('sections',[]):
        db.add(ResumeSection(resume_id=r.id,section_type=sec.get('sectionType','custom'),heading=sec.get('heading',''),sort_order=sec.get('sortOrder',0),visible=sec.get('visible',True),content=sec.get('content',{})))
    r.version+=1; db.commit(); db.refresh(r); return serialize(r)

@router.get('/me')
def me(user:User=Depends(get_current_user)):
    # Keep the response contract aligned with the React AuthContext User type.
    from app.api.v1.endpoints.onboarding import user_payload
    return user_payload(user)
@router.patch('/me')
def update_me(payload:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    if 'displayName' in payload: user.display_name=payload['displayName']
    if 'settings' in payload: user.settings=payload['settings']
    db.commit(); db.refresh(user); return me(user)
@router.delete('/me',status_code=202)
def delete_account(db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    from datetime import datetime,timezone
    user.deleted_at=datetime.now(timezone.utc); user.status='deletion_requested'; db.commit()
    return {'message':'Account deletion requested. Complete identity deletion through the Supabase Auth administrative workflow.'}
@router.get('/profile')
def get_profile(db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    p=db.query(Profile).filter_by(user_id=user.id).first()
    if not p: p=Profile(user_id=user.id); db.add(p); db.commit(); db.refresh(p)
    records=db.query(CareerRecord).filter_by(user_id=user.id,status='active').order_by(CareerRecord.created_at).all()
    categories={'work':'experience','experience':'experience','employment':'experience','education':'education','project':'projects','projects':'projects','skill':'skills','skills':'skills','certification':'certifications','certifications':'certifications','achievement':'achievements','achievements':'achievements','language':'languages','languages':'languages','soft_skills':'soft_skills','publications':'publications','volunteer':'volunteer','internships':'internships','awards':'awards','interests':'interests','references':'references'}
    items=[]
    for r in records:
        d=r.data or {}
        items.append({'id':str(r.id),'section':categories.get((r.category or '').lower(), 'experience'),'title':r.title or r.position or 'Untitled','subtitle':r.organization or d.get('subtitle') or r.position,'start':r.start_date,'end':r.end_date,'description':r.description or d.get('description'),'evidence':d.get('evidence'),'createdAt':r.created_at.isoformat(),'updatedAt':r.updated_at.isoformat()})
    return {'firstName':p.first_name or '', 'lastName':p.last_name or '', 'headline':p.headline or '', 'summary':p.summary or '', 'location':p.location or '', 'phone':p.phone or '', 'preferences':p.preferences or {}, 'core':{'fullName':' '.join(x for x in [p.first_name,p.last_name] if x),'headline':p.headline or '', 'email':user.email,'phone':p.phone or '', 'location':p.location or '', 'summary':p.summary or '', 'targetRole':(p.preferences or {}).get('targetRole','')},'items':items,'completeness':round(sum(bool(x) for x in [p.first_name,p.last_name,p.headline,p.summary,p.location])/5*100)}

@router.put('/profile')
def put_profile(payload:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    p=db.query(Profile).filter_by(user_id=user.id).first()
    if not p: p=Profile(user_id=user.id); db.add(p)
    if 'fullName' in payload:
        names=str(payload['fullName']).strip().split(None,1); p.first_name=names[0] if names else ''; p.last_name=names[1] if len(names)>1 else ''
    if 'firstName' in payload: p.first_name=payload['firstName']
    if 'lastName' in payload: p.last_name=payload['lastName']
    fields={'headline':'headline','summary':'summary','location':'location','phone':'phone','preferences':'preferences'}
    for k,v in payload.items():
        if k in fields: setattr(p,fields[k],v)
    if 'targetRole' in payload: p.preferences={**(p.preferences or {}),'targetRole':payload['targetRole']}
    db.commit(); db.refresh(p); return get_profile(db,user)

@router.post('/profile/items',status_code=201)
def create_profile_item(payload:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    allowed={'experience','education','projects','skills','certifications','achievements','languages','soft_skills','publications','volunteer','internships','awards','interests','references'}
    section=str(payload.get('section') or 'experience')
    if section not in allowed: raise HTTPException(422,'Unsupported profile section')
    row=CareerRecord(user_id=user.id,category=section,title=str(payload.get('title') or 'Untitled')[:255],description=payload.get('description'),organization=payload.get('subtitle'),position=payload.get('subtitle'),start_date=payload.get('start'),end_date=payload.get('end'),data={'evidence':payload.get('evidence')},source='user_provided',status='active')
    db.add(row); db.commit(); db.refresh(row)
    return {'id':str(row.id),'section':section,'title':row.title,'subtitle':row.organization,'start':row.start_date,'end':row.end_date,'description':row.description,'evidence':(row.data or {}).get('evidence'),'createdAt':row.created_at.isoformat(),'updatedAt':row.updated_at.isoformat()}

@router.patch('/profile/items/{item_id}')
def update_profile_item(item_id:str,payload:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    try: key=UUID(item_id)
    except Exception: raise HTTPException(404,'Profile item not found')
    row=db.query(CareerRecord).filter_by(id=key,user_id=user.id).first()
    if not row: raise HTTPException(404,'Profile item not found')
    mapping={'section':'category','title':'title','description':'description','subtitle':'organization','start':'start_date','end':'end_date'}
    for k,v in payload.items():
        if k in mapping: setattr(row,mapping[k],v)
    if 'evidence' in payload: row.data={**(row.data or {}),'evidence':payload['evidence']}
    db.commit(); db.refresh(row)
    return {'id':str(row.id),'section':row.category,'title':row.title,'subtitle':row.organization,'start':row.start_date,'end':row.end_date,'description':row.description,'evidence':(row.data or {}).get('evidence'),'createdAt':row.created_at.isoformat(),'updatedAt':row.updated_at.isoformat()}

@router.delete('/profile/items/{item_id}',status_code=204)
def delete_profile_item(item_id:str,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    try: key=UUID(item_id)
    except Exception: raise HTTPException(404,'Profile item not found')
    row=db.query(CareerRecord).filter_by(id=key,user_id=user.id).first()
    if not row: raise HTTPException(404,'Profile item not found')
    db.delete(row); db.commit()

@router.post('/truthguard/validate')
def truthguard(payload:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    text=payload.get('text',''); facts=[r.title+' '+(r.description or '') for r in db.query(CareerRecord).filter_by(user_id=user.id).all()]
    result=validate_claims(text,facts)
    for f in result['findings']: db.add(Claim(user_id=user.id,text=f['claim'],classification=f['classification'],severity=f['severity'],explanation=f['explanation']))
    db.commit(); return result
@router.post('/jobs/{job_id}/analyze')
def match_job(job_id:str,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    job=db.query(Job).filter_by(id=job_id,user_id=user.id).first()
    if not job: raise HTTPException(404,'Job not found')
    records=db.query(CareerRecord).filter_by(user_id=user.id).all(); profile=' '.join((x.title or '')+' '+(x.description or '')+' '+str(x.data) for x in records)
    result=analyze_job(job.description,profile,job.requirements.get('skills',[])); row=JobAnalysis(user_id=user.id,job_id=job.id,score=result['score'],breakdown=result['breakdown'],recommendations=result['recommendations']); db.add(row); db.commit(); result['analysisId']=str(row.id); return result
@router.patch('/applications/{application_id}/status')
def application_status(application_id:str,payload:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    a=db.query(Application).filter_by(id=application_id,user_id=user.id).first()
    if not a: raise HTTPException(404,'Application not found')
    allowed={'saved','preparing','applied','assessment','interview','offer','rejected','withdrawn','other'}; new=payload.get('status')
    if new not in allowed: raise HTTPException(422,'Unsupported application status')
    old=a.status; a.status=new; db.add(ApplicationEvent(application_id=a.id,user_id=user.id,event_type='status_changed',payload={'from':old,'to':new})); db.commit(); return serialize(a)
@router.get('/applications/{application_id}/timeline')
def application_timeline(application_id:str,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    a=db.query(Application).filter_by(id=application_id,user_id=user.id).first()
    if not a: raise HTTPException(404,'Application not found')
    return serialize(db.query(ApplicationEvent).filter_by(application_id=a.id,user_id=user.id).order_by(ApplicationEvent.created_at).all())
@router.get('/resumes/{resume_id}/export/{format}')
def export_resume(resume_id:str,format:str,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    r=db.query(Resume).filter_by(id=resume_id,user_id=user.id).first()
    if not r: raise HTTPException(404,'Resume not found')
    sections=serialize(db.query(ResumeSection).filter_by(resume_id=r.id,visible=True).order_by(ResumeSection.sort_order).all())
    if format=='docx': data=build_docx(r.name,sections); media='application/vnd.openxmlformats-officedocument.wordprocessingml.document'; ext='docx'
    elif format=='pdf': data=build_pdf(r.name,sections); media='application/pdf'; ext='pdf'
    else: raise HTTPException(400,'Format must be pdf or docx')
    return Response(data,media_type=media,headers={'Content-Disposition':f'attachment; filename="resume-{r.id}.{ext}"'})
@router.post('/files',status_code=201)
async def upload_file(file:UploadFile=File(...),db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    return serialize(await store_upload(file,user,db))
@router.delete('/files/{file_id}',status_code=204)
def delete_file(file_id:str,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    row=db.query(StoredFile).filter_by(id=file_id,user_id=user.id).first()
    if not row: raise HTTPException(404,'File not found')
    if not settings.supabase_url or not settings.supabase_service_role_key: raise HTTPException(503,'Supabase Storage is not configured')
    from supabase import create_client
    client=create_client(settings.supabase_url,settings.supabase_service_role_key)
    client.storage.from_(row.bucket).remove([row.path])
    db.delete(row); db.commit()

@router.get('/files/{file_id}/signed-url')
def get_signed_file(file_id:str,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    row=db.query(StoredFile).filter_by(id=file_id,user_id=user.id).first()
    if not row: raise HTTPException(404,'File not found')
    return signed_url(row,user)
@router.get('/public/portfolios/{slug}')
def public_portfolio(slug:str,db:Session=Depends(get_db)):
    """Return the exact PublicPortfolio contract consumed by the React page."""
    from app.models.entities import PortfolioProject
    p=db.query(Portfolio).filter_by(slug=slug,is_public=True).first()
    if not p: raise HTTPException(404,'Portfolio not found')
    profile=db.query(Profile).filter_by(user_id=p.user_id).first()
    owner=db.query(User).filter_by(id=p.user_id).first()
    data=p.data or {}
    name=' '.join(x for x in ((profile.first_name if profile else None),(profile.last_name if profile else None)) if x)
    projects=db.query(PortfolioProject).filter_by(portfolio_id=p.id).order_by(PortfolioProject.sort_order).all()
    records=db.query(CareerRecord).filter_by(user_id=p.user_id,status='active').all()
    def item(row,section):
        return {'id':str(row.id),'section':section,'title':row.title or row.position or row.organization or '',
                'subtitle':row.position or row.organization or None,'start':row.start_date,'end':row.end_date,
                'description':row.description,'evidence':(row.data or {}).get('evidence'),
                'createdAt':row.created_at.isoformat() if row.created_at else '',
                'updatedAt':row.updated_at.isoformat() if row.updated_at else ''}
    portfolio={'slug':p.slug,'title':p.title,'tagline':data.get('tagline',''),
        'about':data.get('about',p.description or ''),'theme':data.get('theme','paper'),
        'showSkills':data.get('showSkills',True),'showExperience':data.get('showExperience',True),
        'showEducation':data.get('showEducation',True),'projectIds':[str(x.id) for x in projects],
        'links':data.get('links',[]),'contactEmail':data.get('contactEmail',''),
        'published':True,'publishedAt':data.get('publishedAt'),
        'updatedAt':p.updated_at.isoformat() if p.updated_at else ''}
    project_items=[{'id':str(x.id),'section':'projects','title':x.title,'subtitle':', '.join(x.technologies or []),
        'description':x.description,'evidence':None,'createdAt':x.created_at.isoformat() if x.created_at else '',
        'updatedAt':x.updated_at.isoformat() if x.updated_at else ''} for x in projects]
    prefs=profile.preferences or {} if profile else {}
    skills=prefs.get('skills',[]) if isinstance(prefs,dict) else []
    experience=[item(x,'experience') for x in records if x.category=='experience'] if portfolio['showExperience'] else []
    education=[item(x,'education') for x in records if x.category=='education'] if portfolio['showEducation'] else []
    return {'portfolio':portfolio,'projects':project_items,'skills':skills if portfolio['showSkills'] else [],
            'experience':experience,'education':education,'ownerName':name or (owner.email.split('@')[0] if owner and owner.email else 'Portfolio owner')}
