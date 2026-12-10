"""Dedicated career-workflow APIs backed by the existing Part 1 SQLAlchemy models.

These routes intentionally reuse existing tables; no schema migration is required.
All queries are scoped to the authenticated user.
"""
from datetime import datetime, timezone
from uuid import UUID, uuid4
from fastapi import APIRouter, Depends, HTTPException, Header
from sqlalchemy.orm import Session
from sqlalchemy import desc
import httpx
from app.database.session import get_db
from app.auth.dependencies import get_current_user
from app.models.entities import (
    User, Application, ApplicationEvent, CoverLetter, InterviewSession,
    InterviewQuestion, Roadmap, Milestone, LinkedInDraft, Portfolio,
    PortfolioProject, Job, Resume, Profile, CareerRecord, JobAnalysis
)

router = APIRouter(tags=["Career workflows"])

def _uuid(value: str, label: str = "Resource") -> UUID:
    try: return UUID(str(value))
    except (ValueError, TypeError, AttributeError): raise HTTPException(404, f"{label} not found")

def _iso(value):
    return value.isoformat() if value else None

def _owned(db, model, ident, user, label="Resource"):
    row = db.query(model).filter(model.id == _uuid(ident, label), model.user_id == user.id).first()
    if not row: raise HTTPException(404, f"{label} not found")
    return row

def _app(row, db, events=None):
    if events is None:
        events = db.query(ApplicationEvent).filter_by(application_id=row.id, user_id=row.user_id).order_by(ApplicationEvent.created_at).all()
    data = row.data or {}
    return {
        "id":str(row.id), "title":row.job_title or row.title, "company":row.company or "",
        "description":row.description or data.get("description",""), "url":data.get("url"),
        "status":row.status, "notes":data.get("notes",""), "followUpAt":_iso(row.follow_up_at),
        "resumeId":str(row.resume_id) if row.resume_id else None,
        "coverLetterId":data.get("coverLetterId"), "interviewPrepId":data.get("interviewPrepId"),
        "match":data.get("match"), "history":[{"status":e.payload.get("to",row.status),"at":_iso(e.created_at)} for e in events if e.event_type=="status_changed"] or [{"status":row.status,"at":_iso(row.created_at)}],
        "createdAt":_iso(row.created_at), "updatedAt":_iso(row.updated_at)
    }

@router.get("/applications")
def list_applications(db:Session=Depends(get_db), user:User=Depends(get_current_user)):
    rows=db.query(Application).filter_by(user_id=user.id).order_by(desc(Application.updated_at)).all()
    if not rows: return []
    ids=[row.id for row in rows]
    events=db.query(ApplicationEvent).filter(ApplicationEvent.user_id==user.id,ApplicationEvent.application_id.in_(ids)).order_by(ApplicationEvent.created_at).all()
    grouped={}
    for event in events: grouped.setdefault(event.application_id,[]).append(event)
    # One application query + one event query instead of an N+1 request pattern.
    return [_app(row,db,grouped.get(row.id,[])) for row in rows]

@router.post("/applications", status_code=201)
def create_application(body:dict, db:Session=Depends(get_db), user:User=Depends(get_current_user)):
    title=str(body.get("title") or "").strip()
    if not title: raise HTTPException(422,"Job title is required")
    status=str(body.get("status") or "saved")
    allowed={"saved","preparing","applied","assessment","interview","offer","rejected","withdrawn"}
    if status not in allowed: raise HTTPException(422,"Unsupported application status")
    data={"url":body.get("url"),"notes":body.get("notes",""),"description":body.get("description","")}
    row=Application(user_id=user.id,title=title,job_title=title,company=str(body.get("company") or "")[:255],status=status,data=data,description=data["description"])
    if body.get("resumeId"):
        resume=_owned(db,Resume,body["resumeId"],user,"Resume"); row.resume_id=resume.id
    db.add(row); db.flush()
    db.add(ApplicationEvent(application_id=row.id,user_id=user.id,event_type="created",payload={"status":status}))
    db.commit(); db.refresh(row); return _app(row,db)

@router.get("/applications/{application_id}")
def get_application(application_id:str,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    return _app(_owned(db,Application,application_id,user,"Application"),db)

@router.patch("/applications/{application_id}")
def update_application(application_id:str,body:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    row=_owned(db,Application,application_id,user,"Application"); data=dict(row.data or {})
    for key in ("title","company","status","notes","url","description","followUpAt","resumeId","match"):
        if key not in body: continue
        value=body[key]
        if key=="title":
            value=str(value).strip()
            if not value: raise HTTPException(422,"Job title cannot be empty")
            row.title=row.job_title=value
        elif key=="company": row.company=str(value or "")[:255]
        elif key=="status":
            if value not in {"saved","preparing","applied","assessment","interview","offer","rejected","withdrawn"}: raise HTTPException(422,"Unsupported application status")
            if row.status != value:
                db.add(ApplicationEvent(application_id=row.id,user_id=user.id,event_type="status_changed",payload={"from":row.status,"to":value}))
                row.status=value
        elif key=="resumeId":
            row.resume_id=_owned(db,Resume,value,user,"Resume").id if value else None
        elif key=="followUpAt":
            try: row.follow_up_at=datetime.fromisoformat(value.replace("Z","+00:00")) if value else None
            except Exception: raise HTTPException(422,"Invalid follow-up date")
        else:
            data[key]=value
            if key=="description": row.description=str(value or "")
    row.data=data; db.commit(); db.refresh(row); return _app(row,db)

@router.delete("/applications/{application_id}",status_code=204)
def delete_application(application_id:str,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    row=_owned(db,Application,application_id,user,"Application"); db.delete(row); db.commit()

# Cover letters use the existing CoverLetter.data JSON field for editor metadata and snapshots.
def _letter(row):
    d=row.data or {}
    return {"id":str(row.id),"title":row.title,"content":row.body or d.get("content",""),"tone":d.get("tone","formal"),"recipient":d.get("recipient",""),"applicationId":str(row.application_id) if row.application_id else None,"resumeId":str(row.resume_id) if row.resume_id else None,"versions":d.get("versions",[]),"generated":bool(d.get("generated",False)),"createdAt":_iso(row.created_at),"updatedAt":_iso(row.updated_at)}

@router.get("/cover-letters")
def list_letters(db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    return [_letter(x) for x in db.query(CoverLetter).filter_by(user_id=user.id).order_by(desc(CoverLetter.updated_at)).all()]

@router.post("/cover-letters",status_code=201)
def create_letter(body:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    title=str(body.get("title") or "").strip()
    if not title: raise HTTPException(422,"Cover letter title is required")
    data={"content":body.get("content",""),"tone":body.get("tone","formal"),"recipient":body.get("recipient",""),"versions":[]}
    row=CoverLetter(user_id=user.id,title=title,body=str(data["content"]),data=data,application_id=_optional_owned_id(db,Application,body.get("applicationId"),user),resume_id=_optional_owned_id(db,Resume,body.get("resumeId"),user))
    db.add(row); db.commit(); db.refresh(row); return _letter(row)

@router.get("/cover-letters/{letter_id}")
def get_letter(letter_id:str,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    return _letter(_owned(db,CoverLetter,letter_id,user,"Cover letter"))

@router.patch("/cover-letters/{letter_id}")
def update_letter(letter_id:str,body:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    row=_owned(db,CoverLetter,letter_id,user,"Cover letter"); d=dict(row.data or {})
    for k in ("title","content","tone","recipient"):
        if k in body:
            if k=="title": row.title=str(body[k]).strip()[:255]
            elif k=="content": row.body=str(body[k]); d["content"]=row.body
            else: d[k]=body[k]
    for k,m in (("applicationId",Application),("resumeId",Resume)):
        if k in body: setattr(row,"application_id" if k=="applicationId" else "resume_id",_optional_owned_id(db,m,body[k],user))
    row.data=d; db.commit(); db.refresh(row); return _letter(row)

@router.delete("/cover-letters/{letter_id}",status_code=204)
def delete_letter(letter_id:str,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    row=_owned(db,CoverLetter,letter_id,user,"Cover letter"); db.delete(row); db.commit()

def _optional_owned_id(db,model,ident,user):
    return _owned(db,model,ident,user).id if ident else None

# InterviewSession rows are differentiated by session_type='prep' or 'mock'.
def _prep(row,db):
    d=row.data or {}
    questions=d.get("questions")
    if questions is None:
        questions=[{"id":str(q.id),"category":q.category,"text":q.prompt,"answer":q.answer or "","tip":"","starred":False} for q in db.query(InterviewQuestion).filter_by(session_id=row.id).all()]
    return {"id":str(row.id),"applicationId":d.get("applicationId"),"role":d.get("role") or row.title,"company":d.get("company"),"questions":questions,"development":False,"createdAt":_iso(row.created_at),"updatedAt":_iso(row.updated_at)}

@router.get("/interview/preps")
def list_preps(db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    rows=db.query(InterviewSession).filter_by(user_id=user.id,session_type="prep").order_by(desc(InterviewSession.updated_at)).all()
    return [_prep(x,db) for x in rows]

@router.post("/interview/preps/generate",status_code=201)
def generate_prep(body:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    role=str(body.get("role") or "").strip(); app=None
    if body.get("applicationId"):
        app=_owned(db,Application,body["applicationId"],user,"Application")
        role=role or app.job_title or app.title
    if not role: raise HTTPException(422,"Target role is required")
    count=max(1,min(int(body.get("count") or 8),20))
    prompts=[
      ("behavioural",f"Tell me about a time you demonstrated a key skill required for a {role} role."),
      ("role",f"What would your first 90 days in a {role} position look like?"),
      ("motivation",f"Why are you interested in this {role} opportunity?"),
      ("technical",f"Walk me through how you would approach a challenging problem in {role}."),
      ("behavioural","Describe a difficult stakeholder situation and how you handled it."),
      ("technical","How do you validate the quality and impact of your work?"),
      ("role","Which tools and methods are most important in this role, and why?"),
      ("behavioural","Tell me about a mistake, what you learned, and what you changed.")
    ]
    qs=[{"id":str(i+1),"category":prompts[i%len(prompts)][0],"text":prompts[i%len(prompts)][1],"tip":"Use a specific example and explain the outcome.","answer":"","starred":False} for i in range(count)]
    d={"role":role,"company":body.get("company") or (app.company if app else None),"applicationId":str(app.id) if app else None,"questions":qs}
    row=InterviewSession(user_id=user.id,title=role,description="Interview preparation",data=d,status="draft",session_type="prep")
    db.add(row); db.commit(); db.refresh(row); return _prep(row,db)

@router.get("/interview/preps/{prep_id}")
def get_prep(prep_id:str,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    row=_owned(db,InterviewSession,prep_id,user,"Interview preparation")
    if row.session_type!="prep": raise HTTPException(404,"Interview preparation not found")
    return _prep(row,db)

@router.patch("/interview/preps/{prep_id}")
def update_prep(prep_id:str,body:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    row=_owned(db,InterviewSession,prep_id,user,"Interview preparation")
    if row.session_type!="prep": raise HTTPException(404,"Interview preparation not found")
    d=dict(row.data or {})
    if "questions" in body:
        if not isinstance(body["questions"],list) or len(body["questions"])>40: raise HTTPException(422,"Invalid question list")
        d["questions"]=body["questions"]
    row.data=d; db.commit(); db.refresh(row); return _prep(row,db)

@router.delete("/interview/preps/{prep_id}",status_code=204)
def delete_prep(prep_id:str,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    row=_owned(db,InterviewSession,prep_id,user,"Interview preparation")
    if row.session_type!="prep": raise HTTPException(404,"Interview preparation not found")
    db.delete(row); db.commit()

def _mock(row):
    d=row.data or {}
    return {"id":str(row.id),"applicationId":d.get("applicationId"),"role":d.get("role") or row.title,"mode":d.get("mode","mixed"),"status":"complete" if row.status=="complete" else "active","turns":d.get("turns",[]),"current":d.get("current",0),"startedAt":_iso(row.created_at),"completedAt":_iso(row.updated_at) if row.status=="complete" else None,"summary":d.get("summary")}

@router.get("/interview/sessions")
def list_sessions(db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    rows=db.query(InterviewSession).filter_by(user_id=user.id,session_type="mock").order_by(desc(InterviewSession.updated_at)).all()
    return [_mock(x) for x in rows]

@router.post("/interview/sessions",status_code=201)
def start_session(body:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    app=_owned(db,Application,body["applicationId"],user,"Application") if body.get("applicationId") else None
    role=str(body.get("role") or (app.job_title if app else "")).strip()
    if not role: raise HTTPException(422,"Target role is required")
    mode=body.get("mode","mixed")
    if mode not in {"behavioural","technical","mixed"}: raise HTTPException(422,"Invalid interview mode")
    count=max(1,min(int(body.get("count") or 8),20))
    categories=["behavioural","technical"] if mode=="mixed" else [mode]
    prompts=["Tell me about a challenging project and your contribution.","How would you solve a complex problem in this role?","Describe a measurable result you delivered.","How do you handle competing priorities?","Explain a technical decision you made and its trade-offs."]
    turns=[{"questionId":str(i+1),"question":prompts[i%len(prompts)],"category":categories[i%len(categories)]} for i in range(count)]
    row=InterviewSession(user_id=user.id,title=role,description="Mock interview",status="active",session_type="mock",data={"role":role,"mode":mode,"applicationId":str(app.id) if app else None,"turns":turns,"current":0})
    db.add(row); db.commit(); db.refresh(row); return _mock(row)

@router.get("/interview/sessions/{session_id}")
def get_session(session_id:str,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    row=_owned(db,InterviewSession,session_id,user,"Interview session")
    if row.session_type!="mock": raise HTTPException(404,"Interview session not found")
    return _mock(row)

@router.post("/interview/sessions/{session_id}/answers")
def answer_session(session_id:str,body:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    row=_owned(db,InterviewSession,session_id,user,"Interview session")
    if row.session_type!="mock": raise HTTPException(404,"Interview session not found")
    d=dict(row.data or {}); turns=list(d.get("turns",[])); qid=str(body.get("questionId",""))
    turn=next((x for x in turns if x.get("questionId")==qid),None)
    if not turn: raise HTTPException(404,"Question not found")
    answer=str(body.get("answer") or "").strip()
    if not answer: raise HTTPException(422,"Answer is required")
    words=answer.split(); has_result=any(x in answer.lower() for x in ("result","increased","reduced","improved","delivered","saved"))
    score=min(100, max(25, 45+min(len(words),100)//3+(15 if has_result else 0)))
    feedback={"score":score,"strengths":["You provided a direct response."],"improvements":["Add a measurable outcome and explain your personal contribution."],"metrics":{"words":len(words),"hasResult":has_result,"usesStructure":all(x in answer.lower() for x in ("situation","task","action","result")),"fillerWords":sum(answer.lower().split().count(x) for x in ("um","uh","like"))},"development":False}
    turn.update({"answer":answer,"seconds":max(0,min(int(body.get("seconds") or 0),7200)),"feedback":feedback}); d["turns"]=turns; d["current"]=min(len(turns),int(d.get("current",0))+1)
    row.data=d; db.commit(); db.refresh(row); return {"session":_mock(row),"feedback":feedback}

@router.post("/interview/sessions/{session_id}/skip")
def skip_session_question(session_id:str,body:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    row=_owned(db,InterviewSession,session_id,user,"Interview session"); d=dict(row.data or {}); turns=list(d.get("turns",[]))
    turn=next((x for x in turns if x.get("questionId")==str(body.get("questionId"))),None)
    if not turn: raise HTTPException(404,"Question not found")
    turn["skipped"]=True; d["turns"]=turns; d["current"]=min(len(turns),int(d.get("current",0))+1); row.data=d; db.commit(); db.refresh(row); return _mock(row)

@router.post("/interview/sessions/{session_id}/complete")
def complete_session(session_id:str,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    row=_owned(db,InterviewSession,session_id,user,"Interview session"); d=dict(row.data or {}); turns=d.get("turns",[])
    scores=[x.get("feedback",{}).get("score",0) for x in turns if x.get("feedback")]
    d["summary"]={"overall":round(sum(scores)/len(scores)) if scores else 0,"answered":sum(bool(x.get("answer")) for x in turns),"skipped":sum(bool(x.get("skipped")) for x in turns),"themes":["Use specific examples","Quantify outcomes"],"next":["Practise concise STAR answers","Review role-specific fundamentals"]}
    row.data=d; row.status="complete"; db.commit(); db.refresh(row); return _mock(row)

@router.delete("/interview/sessions/{session_id}",status_code=204)
def delete_session(session_id:str,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    row=_owned(db,InterviewSession,session_id,user,"Interview session"); db.delete(row); db.commit()

# Roadmap items are Milestone rows belonging to the user's latest active roadmap.
def _roadmap(db,user,create=False):
    row=db.query(Roadmap).filter_by(user_id=user.id,status="active").order_by(desc(Roadmap.updated_at)).first()
    if row is None and create:
        row=Roadmap(user_id=user.id,title="Career roadmap",target_role=""); db.add(row); db.flush()
    return row

def _milestone(row):
    d=row.data if hasattr(row,"data") else {}
    return {"id":str(row.id),"title":row.title,"skill":(d or {}).get("skill",row.title),"kind":(d or {}).get("kind","learn"),"status":{"pending":"todo","in_progress":"doing","completed":"done"}.get(row.status,row.status),"dueAt":row.due_date,"notes":(d or {}).get("notes",""),"addedToProfile":bool((d or {}).get("addedToProfile",False)),"createdAt":_iso(row.created_at),"updatedAt":_iso(row.updated_at)}

@router.get("/career/roadmap")
def list_roadmap(db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    road=_roadmap(db,user)
    if not road: return []
    return [_milestone_with_meta(x,road) for x in db.query(Milestone).filter_by(roadmap_id=road.id).order_by(Milestone.sort_order,Milestone.created_at).all()]

@router.post("/career/roadmap",status_code=201)
def add_roadmap_item(body:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    title=str(body.get("title") or "").strip()
    if not title: raise HTTPException(422,"Roadmap item title is required")
    road=_roadmap(db,user,True); state={"todo":"pending","doing":"in_progress","done":"completed"}.get(body.get("status"),"pending")
    row=Milestone(roadmap_id=road.id,title=title,status=state,due_date=body.get("dueAt"),sort_order=int(body.get("sortOrder",0)))
    row.data={"skill":body.get("skill") or title,"kind":body.get("kind","learn"),"notes":body.get("notes",""),"addedToProfile":bool(body.get("addedToProfile",False))}
    # Milestone has no data column; persist extra fields in roadmap.data keyed by milestone id.
    meta=dict(road.data or {}); row_data=row.data; db.add(row); db.flush(); meta[str(row.id)]=row_data; road.data=meta
    db.commit(); db.refresh(row); return _milestone_with_meta(row,road)

def _milestone_with_meta(row,road):
    class Proxy: pass
    p=Proxy()
    for k in ("id","title","status","due_date","created_at","updated_at"): setattr(p,k,getattr(row,k))
    p.data=(road.data or {}).get(str(row.id),{})
    return _milestone(p)

@router.patch("/career/roadmap/{item_id}")
def update_roadmap_item(item_id:str,body:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    try: mid=UUID(item_id)
    except Exception: raise HTTPException(404,"Roadmap item not found")
    row=db.query(Milestone).join(Roadmap,Roadmap.id==Milestone.roadmap_id).filter(Milestone.id==mid,Roadmap.user_id==user.id).first()
    if not row: raise HTTPException(404,"Roadmap item not found")
    road=db.query(Roadmap).filter_by(id=row.roadmap_id,user_id=user.id).first(); meta=dict(road.data or {}); d=dict(meta.get(str(row.id),{}))
    for k in ("title","skill","kind","notes","addedToProfile"):
        if k in body:
            if k=="title": row.title=str(body[k])[:255]
            else: d[k]=body[k]
    if "status" in body: row.status={"todo":"pending","doing":"in_progress","done":"completed"}.get(body["status"],body["status"])
    if "dueAt" in body: row.due_date=body["dueAt"]
    meta[str(row.id)]=d; road.data=meta; db.commit(); db.refresh(row); return _milestone_with_meta(row,road)

@router.delete("/career/roadmap/{item_id}",status_code=204)
def delete_roadmap_item(item_id:str,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    try: mid=UUID(item_id)
    except Exception: raise HTTPException(404,"Roadmap item not found")
    row=db.query(Milestone).join(Roadmap,Roadmap.id==Milestone.roadmap_id).filter(Milestone.id==mid,Roadmap.user_id==user.id).first()
    if not row: raise HTTPException(404,"Roadmap item not found")
    road=db.query(Roadmap).filter_by(id=row.roadmap_id).first(); meta=dict(road.data or {}); meta.pop(str(row.id),None); road.data=meta; db.delete(row); db.commit()

@router.post("/career/roadmap/generate")
def generate_roadmap(body:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    skills=[str(x).strip() for x in body.get("skills",[]) if str(x).strip()][:12]
    if not skills:
        profile=db.query(Profile).filter_by(user_id=user.id).first()
        skills=(profile.preferences or {}).get("skills",[]) if profile else []
    if not skills:
        # Fall back to saved skill records and persisted job-match recommendations.
        records=db.query(CareerRecord).filter_by(user_id=user.id,status="active").all()
        skills=[str(x.title).strip() for x in records if x.category in {"skill","skills"} and x.title]
    if not skills:
        for analysis in db.query(JobAnalysis).filter_by(user_id=user.id).all():
            for item in (analysis.recommendations or []):
                if isinstance(item,dict):
                    skill=str(item.get("skill") or item.get("name") or "").strip()
                    if skill and skill not in skills: skills.append(skill)
    skills=list(dict.fromkeys(skills))[:12]
    # No evidence to generate from is not a validation failure. The UI can
    # continue to add a manually authored roadmap item.
    if not skills:
        return []
    road=_roadmap(db,user,True); meta=dict(road.data or {})
    for i,skill in enumerate(skills):
        row=Milestone(roadmap_id=road.id,title=f"Build proficiency in {skill}",status="pending",sort_order=i)
        db.add(row); db.flush(); meta[str(row.id)]={"skill":skill,"kind":"learn","notes":"Define a learning outcome, practise it, and document evidence."}
    road.data=meta; db.commit()
    return list_roadmap(db,user)

# Skill gap report is evidence-derived from the user's saved job descriptions/analyses.
@router.get("/career/gaps")
def career_gaps(db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    apps=db.query(Application).filter_by(user_id=user.id).all(); analyses=db.query(JobAnalysis).filter_by(user_id=user.id).all()
    counts={}
    for analysis in analyses:
        for item in (analysis.recommendations or []):
            if isinstance(item,dict):
                skill=str(item.get("skill") or item.get("name") or "").strip()
            else:
                import re
                match=re.search(r"Build evidence for (.+?)\.?$",str(item),re.I)
                skill=match.group(1).strip() if match else str(item).strip()
            if skill:
                counts.setdefault(skill,{"occurrences":0,"applicationIds":[],"severity":"medium","status":"missing"}); counts[skill]["occurrences"]+=1
    gaps=[]
    # Milestone has no JSON data column. Skill metadata is stored on its owning
    # Roadmap.data map, keyed by milestone ID, by the roadmap generator.
    roadmap_rows=db.query(Roadmap).filter_by(user_id=user.id).all()
    roadmap_skills=set()
    if roadmap_rows:
        roadmap_ids=[r.id for r in roadmap_rows]
        milestone_rows=db.query(Milestone).filter(Milestone.roadmap_id.in_(roadmap_ids)).all()
        metadata_by_roadmap={r.id:(r.data or {}) for r in roadmap_rows}
        for milestone in milestone_rows:
            metadata=metadata_by_roadmap.get(milestone.roadmap_id,{})
            skill=(metadata.get(str(milestone.id)) or {}).get("skill")
            if skill: roadmap_skills.add(str(skill).casefold())
    for skill,item in counts.items():
        item["severity"]="high" if item["occurrences"]>=3 else "medium" if item["occurrences"]==2 else "low"
        item["applicationIds"]=[]
        gaps.append({"skill":skill,**item,"inRoadmap":skill.casefold() in roadmap_skills})
    return {"gaps":gaps,"analysedApplications":len({str(x.job_id) for x in analyses}),"generatedAt":datetime.now(timezone.utc).isoformat(),"development":False}

@router.get("/linkedin")
def get_linkedin(db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    row=db.query(LinkedInDraft).filter_by(user_id=user.id).order_by(desc(LinkedInDraft.updated_at)).first()
    default_plan=[
        {"id":"profile-photo","title":"Review your profile photo and banner","detail":"Use a clear, current photo and a simple banner that supports your professional positioning.","done":False},
        {"id":"headline-refresh","title":"Refresh your headline","detail":"State your target role, strongest relevant skills and the value you bring. Keep it specific and truthful.","done":False},
        {"id":"about-story","title":"Complete your About section","detail":"Write a short first-person story: what you do, evidence of your work, strengths and the roles you are targeting.","done":False},
        {"id":"experience-proof","title":"Add evidence to each experience entry","detail":"Use concise bullets with actions, scope and measurable outcomes where you can substantiate them.","done":False},
        {"id":"skills-review","title":"Review your top skills","detail":"Prioritize skills that match your target roles and that you can demonstrate in an interview.","done":False},
        {"id":"posting-two","title":"Publish two useful posts this week","detail":"Share a project lesson, practical insight, learning note or work sample. Avoid posting claims you cannot support.","done":False},
        {"id":"engage-three","title":"Engage on three days this week","detail":"Spend 10–15 minutes leaving thoughtful comments on relevant industry conversations.","done":False},
        {"id":"weekly-review","title":"Review your profile and activity once this week","detail":"Check profile views, relevant conversations and which topics created useful engagement; adjust next week’s plan.","done":False},
    ]
    if not row: return {"headline":"","about":"","experience":[],"skills":[],"currentHeadline":"","currentAbout":"","profileUrl":"","weeklyPlan":default_plan,"generated":False}
    d=row.data or {}
    return {"headline":d.get("headline",row.title or ""),"about":d.get("about",row.content or ""),"experience":d.get("experience",[]),"skills":d.get("skills",[]),"currentHeadline":d.get("currentHeadline",""),"currentAbout":d.get("currentAbout",""),"profileUrl":d.get("profileUrl",""),"weeklyPlan":d.get("weeklyPlan",default_plan),"updatedAt":_iso(row.updated_at),"generated":False}

@router.put("/linkedin")
def save_linkedin(body:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    row=db.query(LinkedInDraft).filter_by(user_id=user.id).order_by(desc(LinkedInDraft.updated_at)).first()
    if row is None: row=LinkedInDraft(user_id=user.id,title="LinkedIn profile",draft_type="profile",content=""); db.add(row)
    d=dict(row.data or {})
    for k in ("headline","about","experience","skills","currentHeadline","currentAbout","profileUrl","weeklyPlan"):
        if k in body: d[k]=body[k]
    row.title=d.get("headline","LinkedIn profile"); row.content=d.get("about",""); row.data=d; db.commit(); db.refresh(row)
    return get_linkedin(db,user)

@router.post("/linkedin/generate")
def generate_linkedin(db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    profile=db.query(Profile).filter_by(user_id=user.id).first()
    if not profile: raise HTTPException(422,"Complete your profile before generating LinkedIn content")
    name=" ".join(x for x in (profile.first_name,profile.last_name) if x)
    headline=profile.headline or (f"{name} | Career professional" if name else "Career professional")
    about=profile.summary or "Add a concise professional summary based on your verified experience, strengths, and career goals."
    return save_linkedin({"headline":headline,"about":about,"experience":[],"skills":[],"currentHeadline":"","currentAbout":"","profileUrl":""},db,user)

# Portfolio editor and public profile use the existing Portfolio / PortfolioProject tables.
@router.get("/portfolio")
def get_portfolio(db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    row=db.query(Portfolio).filter_by(user_id=user.id).order_by(desc(Portfolio.updated_at)).first()
    if not row: return {"slug":"","title":"","tagline":"","about":"","theme":"paper","showSkills":True,"showExperience":True,"showEducation":True,"projectIds":[],"links":[],"contactEmail":user.email,"published":False}
    d=row.data or {}
    projects=db.query(PortfolioProject).filter_by(portfolio_id=row.id).order_by(PortfolioProject.sort_order).all()
    return {"slug":row.slug,"title":row.title,"tagline":d.get("tagline",""),"about":d.get("about",row.description or ""),"theme":d.get("theme","paper"),"showSkills":d.get("showSkills",True),"showExperience":d.get("showExperience",True),"showEducation":d.get("showEducation",True),"projectIds":[str(x.id) for x in projects],"links":d.get("links",[]),"contactEmail":d.get("contactEmail",user.email),"published":row.is_public,"publishedAt":d.get("publishedAt"),"updatedAt":_iso(row.updated_at)}

@router.put("/portfolio")
def save_portfolio(body:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    slug=str(body.get("slug") or "").strip().lower()
    if not slug or len(slug)>100 or not all(c.isalnum() or c=="-" for c in slug): raise HTTPException(422,"Portfolio slug must contain only letters, numbers, and hyphens")
    row=db.query(Portfolio).filter_by(user_id=user.id).order_by(desc(Portfolio.updated_at)).first()
    conflict=db.query(Portfolio).filter(Portfolio.slug==slug,Portfolio.user_id!=user.id).first()
    if conflict: raise HTTPException(409,"Portfolio slug is already in use")
    if row is None: row=Portfolio(user_id=user.id,slug=slug,title=str(body.get("title") or "Portfolio")); db.add(row)
    row.slug=slug; row.title=str(body.get("title") or row.title)[:255]; row.description=str(body.get("about") or "")[:10000]
    row.data={k:body[k] for k in ("tagline","about","theme","showSkills","showExperience","showEducation","links","contactEmail","publishedAt") if k in body}
    if "published" in body: row.is_public=bool(body["published"])
    db.commit(); db.refresh(row); return get_portfolio(db,user)

@router.get("/portfolio/slug-available")
def portfolio_slug_available(slug:str,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    existing=db.query(Portfolio).filter_by(slug=slug).first()
    return {"available":existing is None or existing.user_id==user.id}

@router.post("/portfolio/publish")
def publish_portfolio(db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    row=db.query(Portfolio).filter_by(user_id=user.id).order_by(desc(Portfolio.updated_at)).first()
    if not row: raise HTTPException(404,"Save your portfolio before publishing")
    d=dict(row.data or {}); d["publishedAt"]=datetime.now(timezone.utc).isoformat(); row.data=d; row.is_public=True; db.commit(); db.refresh(row); return get_portfolio(db,user)

@router.post("/portfolio/unpublish")
def unpublish_portfolio(db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    row=db.query(Portfolio).filter_by(user_id=user.id).order_by(desc(Portfolio.updated_at)).first()
    if not row: raise HTTPException(404,"Portfolio not found")
    row.is_public=False; db.commit(); db.refresh(row); return get_portfolio(db,user)

@router.post("/cover-letters/{letter_id}/versions",status_code=201)
def save_letter_version(letter_id:str,body:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    row=_owned(db,CoverLetter,letter_id,user,"Cover letter"); d=dict(row.data or {}); versions=list(d.get("versions",[]))
    versions.append({"id":str(uuid4()),"label":str(body.get("label") or "Saved version")[:120],"savedAt":datetime.now(timezone.utc).isoformat(),"snapshot":{"content":row.body or "","tone":d.get("tone","formal"),"recipient":d.get("recipient","")}})
    d["versions"]=versions; row.data=d; db.commit(); db.refresh(row); return _letter(row)

@router.post("/cover-letters/{letter_id}/versions/{version_id}/restore")
def restore_letter_version(letter_id:str,version_id:str,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    row=_owned(db,CoverLetter,letter_id,user,"Cover letter"); d=dict(row.data or {})
    version=next((v for v in d.get("versions",[]) if v.get("id")==version_id),None)
    if not version: raise HTTPException(404,"Cover letter version not found")
    snap=version.get("snapshot") or {}; row.body=str(snap.get("content") or ""); d.update({k:snap[k] for k in ("content","tone","recipient") if k in snap}); row.data=d
    db.commit(); db.refresh(row); return _letter(row)

@router.post("/cover-letters/{letter_id}/export")
def export_cover_letter(letter_id:str,body:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    import base64
    from app.services.documents import build_docx, build_pdf
    row=_owned(db,CoverLetter,letter_id,user,"Cover letter"); fmt=str(body.get("format") or "pdf").lower()
    if fmt not in {"pdf","docx"}: raise HTTPException(422,"Format must be pdf or docx")
    sections=[{"heading":row.title,"content":{"text":row.body or ""}}]
    if fmt=="pdf": data=build_pdf(row.title,sections); mime="application/pdf"
    else: data=build_docx(row.title,sections); mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    return {"url":f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"}

@router.post("/jobs/analyse")
def analyse_job_payload(body:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    from app.services.job_matching import analyze_job
    description=str(body.get("description") or "").strip()
    if not description: raise HTTPException(422,"Job description is required")
    records=db.query(CareerRecord).filter_by(user_id=user.id,status="active").all()
    profile=" ".join((x.title or "")+" "+(x.description or "")+" "+str(x.data or {}) for x in records)
    raw=analyze_job(description,profile)
    breakdown=raw.get("breakdown",{})
    matched=breakdown.get("matchedSkills",[]); missing=breakdown.get("missingSkills",[])
    result={
        "id":None,"score":raw.get("score",0),
        "requirements":[{"name":skill,"status":"matched","evidence":"Found in saved career profile","explanation":"This keyword appears in your saved profile."} for skill in matched]
          +[{"name":skill,"status":"missing","explanation":"This requirement was not found in your saved profile."} for skill in missing],
        "strengths":[f"Profile evidence includes {skill}." for skill in matched[:8]],
        "suggestions":[f"Add genuine evidence for {skill} if you have this skill." for skill in missing[:10]],
        "generatedAt":datetime.now(timezone.utc).isoformat(),"illustrative":False,
        "disclaimer":raw.get("disclaimer")
    }
    # Persist the analysis against an owned Job so Career Gap Analyzer can use the
    # same evidence after the user leaves this screen.
    job=Job(user_id=user.id,title=str(body.get("title") or "Analysed role")[:255],company=str(body.get("company") or "")[:255],description=description,location=None,requirements={"skills":matched+missing,"url":body.get("url")})
    db.add(job); db.flush()
    analysis=JobAnalysis(user_id=user.id,job_id=job.id,score=result["score"],breakdown=breakdown,recommendations=[f"Build evidence for {skill}." for skill in missing[:10]])
    db.add(analysis); db.flush(); result["id"]=str(analysis.id)
    if body.get("applicationId"):
        application=_owned(db,Application,body["applicationId"],user,"Application")
        d=dict(application.data or {}); d["match"]=result; application.data=d
        if body.get("description"): application.description=description
    db.commit()
    return result


# Account preferences are persisted in users.settings; no new schema is needed.
def _account_payload(user):
    settings=dict(user.settings or {})
    return {"name":user.display_name or "","email":user.email,"timezone":settings.get("timezone","UTC"),
            "locale":settings.get("locale","en"),"emailVerified":bool(user.email_verified),
            "pendingEmail":settings.get("pendingEmail")}

@router.get("/account")
def get_account(user:User=Depends(get_current_user)):
    return _account_payload(user)

@router.patch("/account")
def update_account(body:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    if "name" in body:
        name=str(body["name"] or "").strip()
        if len(name)>160: raise HTTPException(422,"Name must be 160 characters or fewer")
        user.display_name=name
    settings=dict(user.settings or {})
    if "timezone" in body:
        value=str(body["timezone"] or "UTC").strip()
        if len(value)>80: raise HTTPException(422,"Timezone is too long")
        settings["timezone"]=value or "UTC"
    if "locale" in body:
        value=str(body["locale"] or "en").strip()
        if len(value)>20: raise HTTPException(422,"Locale is too long")
        settings["locale"]=value or "en"
    user.settings=settings; db.commit(); db.refresh(user); return _account_payload(user)

_DEFAULT_NOTIFICATIONS={"followUpReminders":True,"weeklyDigest":False,"productUpdates":True,"securityAlerts":True}
_DEFAULT_PRIVACY={"analytics":False,"improveModels":False,"marketingEmails":False}

@router.get("/account/notifications")
def get_account_notifications(user:User=Depends(get_current_user)):
    prefs=dict((user.settings or {}).get("notifications") or {})
    return {**_DEFAULT_NOTIFICATIONS,**prefs,"securityAlerts":True}

@router.put("/account/notifications")
def save_account_notifications(body:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    settings=dict(user.settings or {}); prefs=dict(settings.get("notifications") or {})
    for key in _DEFAULT_NOTIFICATIONS:
        if key in body and key!="securityAlerts": prefs[key]=bool(body[key])
    prefs["securityAlerts"]=True; settings["notifications"]=prefs; user.settings=settings
    db.commit(); db.refresh(user); return get_account_notifications(user)

@router.get("/account/privacy")
def get_account_privacy(user:User=Depends(get_current_user)):
    prefs=dict((user.settings or {}).get("privacy") or {})
    return {**_DEFAULT_PRIVACY,**prefs}

@router.put("/account/privacy")
def save_account_privacy(body:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    settings=dict(user.settings or {}); prefs=dict(settings.get("privacy") or {})
    for key in _DEFAULT_PRIVACY:
        if key in body: prefs[key]=bool(body[key])
    settings["privacy"]=prefs; user.settings=settings
    db.commit(); db.refresh(user); return get_account_privacy(user)

@router.get("/account/security/sessions")
def list_account_sessions(user:User=Depends(get_current_user)):
    # Supabase Auth owns refresh-token sessions. This API deliberately does not
    # fabricate device sessions; expose an empty list until auth-session
    # enumeration is enabled by the configured Supabase admin integration.
    return []

@router.post("/account/security/password")
async def change_account_password(body:dict, authorization:str|None=Header(default=None)):
    """Verify the current password with Supabase, then update the signed-in user."""
    from app.core.config import settings
    current=str(body.get("current") or "")
    new=str(body.get("next") or "")
    if len(new)<8: raise HTTPException(422,"New password must be at least 8 characters")
    if not current: raise HTTPException(422,"Current password is required")
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401,"Bearer token required")
    if not settings.supabase_url or not settings.supabase_anon_key:
        raise HTTPException(503,"Supabase Auth is not configured; password cannot be changed")
    access_token=authorization.split(" ",1)[1]
    async with httpx.AsyncClient(timeout=15) as client:
        # Fetch the verified account email from the current Supabase access token.
        headers={"apikey":settings.supabase_anon_key,"Authorization":authorization}
        user_response=await client.get(f"{settings.supabase_url.rstrip('/')}/auth/v1/user",headers=headers)
        if user_response.status_code>=400: raise HTTPException(401,"Current session could not be verified")
        email=(user_response.json() or {}).get("email")
        if not email: raise HTTPException(401,"Authenticated email was not returned by Supabase")
        verify=await client.post(f"{settings.supabase_url.rstrip('/')}/auth/v1/token?grant_type=password",headers={"apikey":settings.supabase_anon_key,"Content-Type":"application/json"},json={"email":email,"password":current})
        if verify.status_code>=400: raise HTTPException(400,"Current password is incorrect")
        update=await client.put(f"{settings.supabase_url.rstrip('/')}/auth/v1/user",headers={"apikey":settings.supabase_anon_key,"Authorization":f"Bearer {access_token}","Content-Type":"application/json"},json={"password":new})
        if update.status_code>=400:
            detail=(update.json() or {}).get("msg") or (update.json() or {}).get("message") or "Supabase rejected the password update"
            raise HTTPException(update.status_code,detail)
    return {"message":"Password updated successfully"}
