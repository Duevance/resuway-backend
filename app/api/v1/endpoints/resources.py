from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import or_
from app.database.session import get_db
from app.auth.dependencies import get_current_user
from app.models.entities import (User, CareerRecord, Resume, ResumeSection, Claim, Job, Application, CoverLetter, InterviewSession, InterviewQuestion, Roadmap, Milestone, LinkedInDraft, Portfolio, PortfolioProject, StoredFile, RecordVersion, ResumeVersion, ApplicationEvent, JobAnalysis)
from app.services.serialization import serialize, snake

router = APIRouter(prefix='/resources', tags=['Career resources'])
RESOURCE_MODELS = {
 'career-records': CareerRecord, 'resumes': Resume, 'resume-sections': ResumeSection,
 'claims': Claim, 'jobs': Job, 'applications': Application, 'cover-letters': CoverLetter,
 'interview-sessions': InterviewSession, 'interview-questions': InterviewQuestion,
 'roadmaps': Roadmap, 'milestones': Milestone, 'linkedin-drafts': LinkedInDraft,
 'portfolios': Portfolio, 'portfolio-projects': PortfolioProject,
}
# Explicit writable field allowlists prevent mass assignment of IDs and ownership.
WRITABLE = {
 'career-records': {'category','title','description','data','source','status','start_date','end_date','organization','position'},
 'resumes': {'name','title','description','data','template_key','status'},
 'resume-sections': {'resume_id','section_type','heading','sort_order','visible','content'},
 'claims': {'resume_id','text','classification','severity','status','explanation','source_ref'},
 'jobs': {'company','title','description','location','requirements'},
 'applications': {'title','description','data','company','job_title','status','job_id','resume_id','follow_up_at'},
 'cover-letters': {'title','description','data','application_id','job_id','resume_id','body'},
 'interview-sessions': {'title','description','data','job_id','status','session_type'},
 'interview-questions': {'session_id','prompt','category','answer','feedback'},
 'roadmaps': {'title','description','data','target_role','status'},
 'milestones': {'roadmap_id','title','status','due_date','sort_order'},
 'linkedin-drafts': {'title','description','data','draft_type','content'},
 'portfolios': {'title','description','data','slug','is_public','seo_title','seo_description'},
 'portfolio-projects': {'portfolio_id','title','description','technologies','sort_order'},
}

def scoped_query(db, model, user):
    q = db.query(model)
    if hasattr(model, 'user_id'): q = q.filter(model.user_id == user.id)
    elif model is ResumeSection:
        q = q.join(Resume, Resume.id == ResumeSection.resume_id).filter(Resume.user_id == user.id)
    elif model is InterviewQuestion:
        q = q.join(InterviewSession, InterviewSession.id == InterviewQuestion.session_id).filter(InterviewSession.user_id == user.id)
    elif model is Milestone:
        q = q.join(Roadmap, Roadmap.id == Milestone.roadmap_id).filter(Roadmap.user_id == user.id)
    elif model is PortfolioProject:
        q = q.join(Portfolio, Portfolio.id == PortfolioProject.portfolio_id).filter(Portfolio.user_id == user.id)
    return q

@router.get('/{resource}')
def list_resources(resource: str, q: str|None=None, page: int=Query(1,ge=1), page_size: int=Query(20,ge=1,le=100), db: Session=Depends(get_db), user: User=Depends(get_current_user)):
    model = RESOURCE_MODELS.get(resource)
    if not model: raise HTTPException(404, 'Resource type not found')
    query = scoped_query(db, model, user)
    if q and hasattr(model, 'title'): query = query.filter(or_(model.title.ilike(f'%{q}%'), getattr(model,'description',model.title).ilike(f'%{q}%')))
    total = query.count(); rows = query.order_by(model.created_at.desc()).offset((page-1)*page_size).limit(page_size).all()
    return {'items': serialize(rows), 'page': page, 'pageSize': page_size, 'total': total}

@router.post('/{resource}', status_code=201)
def create_resource(resource: str, payload: dict, db: Session=Depends(get_db), user: User=Depends(get_current_user)):
    model = RESOURCE_MODELS.get(resource)
    if not model: raise HTTPException(404, 'Resource type not found')
    values = {snake(k):v for k,v in payload.items() if snake(k) in WRITABLE[resource]}
    if resource == 'portfolios' and not values.get('slug'): raise HTTPException(422, 'slug is required')
    if resource == 'career-records' and not values.get('category'): raise HTTPException(422, 'category is required')
    parent_checks = {'resume-sections':(Resume,'resume_id'),'interview-questions':(InterviewSession,'session_id'),'milestones':(Roadmap,'roadmap_id'),'portfolio-projects':(Portfolio,'portfolio_id')}
    if resource in parent_checks:
        parent_model, fk = parent_checks[resource]
        parent_id = values.get(fk)
        if not parent_id or not db.query(parent_model).filter_by(id=parent_id,user_id=user.id).first(): raise HTTPException(404,'Parent resource not found')
    if resource == 'applications':
        if values.get('resume_id') and not db.query(Resume).filter_by(id=values['resume_id'],user_id=user.id).first(): raise HTTPException(404,'Resume not found')
        if values.get('job_id') and not db.query(Job).filter_by(id=values['job_id'],user_id=user.id).first(): raise HTTPException(404,'Job not found')
    if resource == 'portfolios' and db.query(Portfolio).filter_by(slug=values['slug']).first(): raise HTTPException(409,'Portfolio slug is already in use')
    if hasattr(model, 'user_id'): values['user_id'] = user.id
    obj = model(**values); db.add(obj); db.commit(); db.refresh(obj)
    return serialize(obj)

@router.get('/{resource}/{item_id}')
def get_resource(resource: str, item_id: str, db: Session=Depends(get_db), user: User=Depends(get_current_user)):
    model = RESOURCE_MODELS.get(resource)
    if not model: raise HTTPException(404, 'Resource type not found')
    obj = scoped_query(db, model, user).filter(model.id == item_id).first()
    if not obj: raise HTTPException(404, 'Resource not found')
    return serialize(obj)

@router.patch('/{resource}/{item_id}')
def update_resource(resource: str, item_id: str, payload: dict, db: Session=Depends(get_db), user: User=Depends(get_current_user)):
    model = RESOURCE_MODELS.get(resource)
    if not model: raise HTTPException(404, 'Resource type not found')
    obj = scoped_query(db, model, user).filter(model.id == item_id).first()
    if not obj: raise HTTPException(404, 'Resource not found')
    changes = {snake(k):v for k,v in payload.items() if snake(k) in WRITABLE[resource]}
    if resource == 'career-records':
        db.add(RecordVersion(record_type='career_record',record_id=str(obj.id),user_id=user.id,snapshot=serialize(obj)))
    if resource == 'resumes':
        sections=db.query(ResumeSection).filter_by(resume_id=obj.id).order_by(ResumeSection.sort_order).all()
        db.add(ResumeVersion(resume_id=obj.id,user_id=user.id,version=obj.version,snapshot={'resume':serialize(obj),'sections':serialize(sections)}))
        obj.version += 1
    parent_checks = {'resume-sections':(Resume,'resume_id'),'interview-questions':(InterviewSession,'session_id'),'milestones':(Roadmap,'roadmap_id'),'portfolio-projects':(Portfolio,'portfolio_id')}
    if resource in parent_checks:
        parent_model, fk = parent_checks[resource]
        parent_id = changes.get(fk, getattr(obj,fk))
        if not db.query(parent_model).filter_by(id=parent_id,user_id=user.id).first(): raise HTTPException(404,'Parent resource not found')
    for k,v in changes.items(): setattr(obj,k,v)
    db.commit(); db.refresh(obj); return serialize(obj)

@router.delete('/{resource}/{item_id}', status_code=204)
def delete_resource(resource: str, item_id: str, db: Session=Depends(get_db), user: User=Depends(get_current_user)):
    model = RESOURCE_MODELS.get(resource)
    if not model: raise HTTPException(404, 'Resource type not found')
    obj = scoped_query(db, model, user).filter(model.id == item_id).first()
    if not obj: raise HTTPException(404, 'Resource not found')
    db.delete(obj); db.commit()
