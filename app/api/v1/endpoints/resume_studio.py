"""Resume Studio API. Uses the existing Resume, ResumeSection and ResumeVersion tables."""
from datetime import datetime, timezone
from uuid import UUID
import re
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from fastapi.responses import Response
from sqlalchemy.orm import Session
from app.database.session import get_db
from app.auth.dependencies import get_current_user
from app.models.entities import User, Resume, ResumeSection, ResumeVersion, CareerRecord, Profile
from app.services.serialization import serialize
from app.services.documents import build_docx, build_pdf, extract_resume_text

router = APIRouter(tags=["Resume Studio"])
SECTION_DEFAULTS = [
    ("experience", "Work Experience"), ("education", "Education"), ("projects", "Projects"),
    ("skills", "Technical Skills"), ("soft_skills", "Soft Skills"), ("certifications", "Certifications"),
    ("achievements", "Achievements"), ("languages", "Languages"), ("publications", "Publications"),
    ("volunteer", "Volunteer Experience"), ("internships", "Internships"), ("awards", "Awards"),
    ("interests", "Interests"), ("references", "References")
]

def owned(db, user, rid):
    try: key = UUID(str(rid))
    except Exception: raise HTTPException(404, "Resume not found")
    row = db.query(Resume).filter_by(id=key, user_id=user.id).first()
    if not row: raise HTTPException(404, "Resume not found")
    return row

def payload(row, db):
    data = row.data or {}
    sections = db.query(ResumeSection).filter_by(resume_id=row.id).order_by(ResumeSection.sort_order, ResumeSection.created_at).all()
    if not sections:
        sections = [ResumeSection(section_type=k, heading=h, sort_order=i, visible=True, content={"entries":[]}) for i,(k,h) in enumerate(SECTION_DEFAULTS)]
    return {
      "id": str(row.id), "name": row.name, "template": row.template_key or "classic",
      "summary": data.get("summary", ""), "excluded": data.get("excluded", []), "layout": data.get("layout", {}),
      "sections": [{"key":s.section_type, "heading":s.heading, "enabled":s.visible, "content":s.content or {}, "sortOrder":s.sort_order} for s in sections],
      "versions": [{"id":str(v.id),"label":(v.snapshot or {}).get("label",f"Version {v.version}"),"savedAt":v.created_at.isoformat(),"snapshot":v.snapshot} for v in db.query(ResumeVersion).filter_by(resume_id=row.id,user_id=row.user_id).order_by(ResumeVersion.created_at).all()],
      "createdAt":row.created_at.isoformat(), "updatedAt":row.updated_at.isoformat()
    }

@router.get("/resumes")
def list_resumes(db:Session=Depends(get_db), user:User=Depends(get_current_user)):
    rows=db.query(Resume).filter_by(user_id=user.id).order_by(Resume.updated_at.desc()).all()
    return [payload(r,db) for r in rows]

@router.post("/resumes", status_code=201)
def create_resume(body:dict, db:Session=Depends(get_db), user:User=Depends(get_current_user)):
    name=str(body.get("name") or "My Resume").strip()[:160]
    if not name: raise HTTPException(422,"Resume name is required")
    row=Resume(user_id=user.id,name=name,title=name,template_key="classic",data={"summary":"","excluded":[]})
    db.add(row); db.flush()
    for i,(key,heading) in enumerate(SECTION_DEFAULTS):
        db.add(ResumeSection(resume_id=row.id,section_type=key,heading=heading,sort_order=i,visible=True,content={"entries":[]}))
    db.commit(); db.refresh(row); return payload(row,db)

@router.get("/resumes/{resume_id}")
def get_resume(resume_id:str,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    return payload(owned(db,user,resume_id),db)

@router.patch("/resumes/{resume_id}")
def update_resume(resume_id:str,body:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    row=owned(db,user,resume_id)
    if "name" in body:
        name=str(body["name"]).strip()
        if not name: raise HTTPException(422,"Resume name is required")
        row.name=name[:160]; row.title=row.name
    if "template" in body: row.template_key=str(body["template"])[:80]
    data=dict(row.data or {})
    for k in ("summary","excluded","customization","layout","formatting"):
        if k in body: data[k]=body[k]
    row.data=data
    if "sections" in body:
        if not isinstance(body["sections"],list) or len(body["sections"])>80: raise HTTPException(422,"Invalid sections")
        existing={s.section_type:s for s in db.query(ResumeSection).filter_by(resume_id=row.id).all()}
        seen=set()
        for i,item in enumerate(body["sections"]):
            if not isinstance(item, dict): raise HTTPException(422,"Each section must be an object")
            key=str(item.get("key") or item.get("sectionType") or "custom")[:60]
            if key in seen: raise HTTPException(422,"Duplicate section key")
            seen.add(key)
            sec=existing.get(key)
            if sec is None: sec=ResumeSection(resume_id=row.id,section_type=key,heading=str(item.get("heading") or key)[:160],sort_order=i,visible=True,content={}); db.add(sec)
            sec.heading=str(item.get("heading") or sec.heading)[:160]
            sec.sort_order=int(item.get("sortOrder",i))
            sec.visible=bool(item.get("enabled",item.get("visible",True)))
            sec.content=item.get("content") if isinstance(item.get("content"),dict) else {"entries":[]}
        # Sections omitted from the submitted editor state are removed, preventing orphaned hidden sections.
        for key, sec in existing.items():
            if key not in seen: db.delete(sec)
    row.version=(row.version or 1)+1
    db.commit(); db.refresh(row); return payload(row,db)

@router.delete("/resumes/{resume_id}",status_code=204)
def delete_resume(resume_id:str,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    row=owned(db,user,resume_id); db.delete(row); db.commit()

@router.post("/resumes/{resume_id}/duplicate",status_code=201)
def duplicate_resume(resume_id:str,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    src=owned(db,user,resume_id)
    row=Resume(user_id=user.id,name=(src.name+" (Copy)")[:160],title=(src.title or src.name)+" (Copy)",description=src.description,data=dict(src.data or {}),template_key=src.template_key,status="draft")
    db.add(row); db.flush()
    for s in db.query(ResumeSection).filter_by(resume_id=src.id).all():
        db.add(ResumeSection(resume_id=row.id,section_type=s.section_type,heading=s.heading,sort_order=s.sort_order,visible=s.visible,content=s.content))
    db.commit(); db.refresh(row); return payload(row,db)

@router.post("/resumes/{resume_id}/versions",status_code=201)
def save_version(resume_id:str,body:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    row=owned(db,user,resume_id); snap=payload(row,db); snap["label"]=str(body.get("label") or "Saved version")[:120]
    v=ResumeVersion(resume_id=row.id,user_id=user.id,version=row.version,snapshot=snap); db.add(v); db.commit(); db.refresh(v)
    return payload(row,db)

@router.post("/resumes/{resume_id}/versions/{version_id}/restore")
def restore_version(resume_id:str,version_id:str,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    row=owned(db,user,resume_id)
    try: vid=UUID(version_id)
    except Exception: raise HTTPException(404,"Version not found")
    v=db.query(ResumeVersion).filter_by(id=vid,resume_id=row.id,user_id=user.id).first()
    if not v: raise HTTPException(404,"Version not found")
    snap=v.snapshot or {}; row.name=snap.get("name",row.name); row.template_key=snap.get("template",row.template_key)
    row.data={"summary":snap.get("summary",""),"excluded":snap.get("excluded",[]),"layout":snap.get("layout",{})}
    db.query(ResumeSection).filter_by(resume_id=row.id).delete()
    for i,s in enumerate(snap.get("sections",[])):
        db.add(ResumeSection(resume_id=row.id,section_type=s.get("key","custom"),heading=s.get("heading","Custom"),sort_order=i,visible=s.get("enabled",True),content=s.get("content",{})))
    row.version+=1; db.commit(); db.refresh(row); return payload(row,db)

@router.post("/resumes/{resume_id}/export")
def export_resume(resume_id:str,body:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    row=owned(db,user,resume_id); fmt=str(body.get("format","pdf")).lower()
    if fmt not in ("pdf","docx"): raise HTTPException(422,"Format must be pdf or docx")
    sections=db.query(ResumeSection).filter_by(resume_id=row.id,visible=True).order_by(ResumeSection.sort_order).all()
    export_sections=[{"heading":s.heading,"content":dict(s.content or {})} for s in sections]
    data=row.data or {}; excluded=set(data.get("excluded",[]))
    records=db.query(CareerRecord).filter_by(user_id=user.id,status="active").order_by(CareerRecord.created_at).all()
    aliases={"work":"experience","work_experience":"experience","employment":"experience","experience":"experience","education":"education","project":"projects","projects":"projects","skill":"skills","skills":"skills","certification":"certifications","certifications":"certifications","achievement":"achievements","achievements":"achievements","language":"languages","languages":"languages"}
    export_by_key={s.section_type:export_sections[i] for i,s in enumerate(sections)}
    for record in records:
        rid=str(record.id); key=aliases.get((record.category or "").lower(),record.category or "experience")
        if rid in excluded or key not in export_by_key: continue
        sec_content=export_by_key[key]["content"]
        entries=sec_content.setdefault("entries",[])
        entries.append({"id":rid,"title":record.title or record.position or "","subtitle":record.organization or record.position or "","start":record.start_date,"end":record.end_date,"description":record.description,"enabled":True})
    if data.get("summary"): export_sections.insert(0,{"heading":"Professional Summary","content":{"text":data["summary"]}})
    profile=db.query(Profile).filter_by(user_id=user.id).first()
    contact=" · ".join(x for x in [profile.headline if profile else None,profile.location if profile else None,user.email,profile.phone if profile else None] if x)
    title=" ".join(x for x in [profile.first_name if profile else None,profile.last_name if profile else None] if x) or row.name
    design=dict(data.get("layout",{})); design["template"]=row.template_key
    if fmt=="docx":
        content=build_docx(title,export_sections,design,contact); media="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    else:
        content=build_pdf(title,export_sections,design,contact); media="application/pdf"
    return Response(content,media_type=media,headers={"Content-Disposition":f'attachment; filename="{re.sub(r"[^a-zA-Z0-9_-]","-",row.name)}.{fmt}"',"Cache-Control":"private, no-store"})

@router.post("/resumes/parse-upload")
async def parse_upload(file:UploadFile=File(...),user:User=Depends(get_current_user)):
    name=file.filename or ""
    allowed=(".pdf",".docx",".png",".jpg",".jpeg",".tif",".tiff",".bmp")
    if not name.lower().endswith(allowed): raise HTTPException(415,"Supported formats: PDF, DOCX, PNG, JPG, TIFF and BMP")
    raw=await file.read(10*1024*1024+1)
    if len(raw)>10*1024*1024: raise HTTPException(413,"Resume exceeds 10 MB limit")
    from app.services.upload_validation import validate_resume_file, InvalidResumeFile
    try: validate_resume_file(name,raw)
    except InvalidResumeFile as exc: raise HTTPException(415,str(exc)) from exc
    try:
        text=extract_resume_text(name,raw)
        ocr_used=False
        if name.lower().endswith(".pdf"):
            try:
                import fitz, pytesseract
                from PIL import Image
                from io import BytesIO
                doc=fitz.open(stream=raw,filetype="pdf")
                if len(doc)>40: raise HTTPException(413,"PDF contains too many pages. Limit is 40 pages.")
                if not text.strip() or len(text.strip()) < max(80,len(doc)*35):
                    pages=[]
                    for page in doc:
                        pix=page.get_pixmap(matrix=fitz.Matrix(2,2),alpha=False)
                        Image.MAX_IMAGE_PIXELS=30_000_000
                        pages.append(pytesseract.image_to_string(Image.open(BytesIO(pix.tobytes("png"))).convert("RGB")))
                    ocr_text="\\n".join(pages)
                    if len(ocr_text.strip())>len(text.strip()): text=ocr_text; ocr_used=True
            except HTTPException: raise
            except Exception as exc:
                if not text.strip(): raise HTTPException(422,"This appears to be a scanned PDF. OCR is unavailable: install Tesseract OCR and the pytesseract/Pillow packages.") from exc
        elif name.lower().endswith((".png",".jpg",".jpeg",".tif",".tiff",".bmp")):
            try:
                import pytesseract
                from PIL import Image
                from io import BytesIO
                Image.MAX_IMAGE_PIXELS=30_000_000
                image=Image.open(BytesIO(raw))
                if image.width*image.height>30_000_000: raise HTTPException(413,"Image dimensions exceed the OCR safety limit.")
                text=pytesseract.image_to_string(image.convert("RGB")); ocr_used=True
            except HTTPException: raise
            except Exception as exc:
                raise HTTPException(422,"Image OCR is unavailable. Install Tesseract OCR and the pytesseract/Pillow packages.") from exc
    except HTTPException: raise
    except Exception as e: raise HTTPException(422,"Resume could not be parsed. Please try another file or enter details manually.") from e
    if not text.strip(): raise HTTPException(422,"No readable text was detected. Improve scan quality or enter details manually.")
    headings={
      "experience":"Experience","work experience":"Experience","professional experience":"Experience","employment":"Experience","employment history":"Experience","career history":"Experience",
      "education":"Education","academic background":"Education","qualifications":"Education","skills":"Skills","technical skills":"Skills","core skills":"Skills","key skills":"Skills","core competencies":"Skills",
      "projects":"Projects","selected projects":"Projects","personal projects":"Projects","certifications":"Certifications","certificates":"Certifications","licenses and certifications":"Certifications",
      "summary":"Professional Summary","professional summary":"Professional Summary","profile":"Professional Summary","profile summary":"Professional Summary","career objective":"Professional Summary","objective":"Professional Summary",
      "achievements":"Achievements","awards":"Achievements","honors and awards":"Achievements","languages":"Languages","publications":"Publications","volunteer experience":"Volunteer Experience","volunteering":"Volunteer Experience"
    }
    chunks=[]; current="Imported content"; lines=[]
    for line in text.splitlines():
        clean=line.strip()
        normalized=re.sub(r"[:：]$", "", clean).strip().casefold()
        if normalized in headings:
            if lines: chunks.append({"heading":current,"text":"\n".join(lines)})
            current=headings[normalized]; lines=[]
        elif clean: lines.append(clean)
    if lines: chunks.append({"heading":current,"text":"\n".join(lines)})
    return {"filename":name,"text":text,"sections":chunks,"characterCount":len(text),"requiresReview":True,"ocrUsed":ocr_used,"notice":"Extracted text is unverified. Review and correct every field before saving. No missing facts were generated."}

@router.post("/ats/general")
def general_ats(body:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    from app.services.resume_intelligence import analyze_general_resume
    text=str(body.get("text") or "")[:100000]
    if not text.strip(): raise HTTPException(422,"Resume text is required")
    report=analyze_general_resume(text)
    report["analysedAt"]=datetime.now(timezone.utc).isoformat()
    save_ats_report(db,user,body,report,"general")
    return report

@router.post("/ats/job-match")
def job_ats(body:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    from app.services.resume_intelligence import analyze_job_match
    resume=str(body.get("resumeText") or "")[:100000]; jd=str(body.get("jobDescription") or "")[:50000]
    if not resume.strip() or not jd.strip(): raise HTTPException(422,"Resume text and job description are required")
    report=analyze_job_match(resume,jd)
    report["analysedAt"]=datetime.now(timezone.utc).isoformat()
    save_ats_report(db,user,body,report,"job_match")
    return report

def save_ats_report(db,user,body,report,mode):
    from app.models.entities import ATSReport
    resume_id=None
    try:
        if body.get("resumeId"): resume_id=UUID(str(body["resumeId"]))
    except Exception: raise HTTPException(422,"Invalid resume ID")
    if resume_id and not db.query(Resume).filter_by(id=resume_id,user_id=user.id).first(): raise HTTPException(404,"Resume not found")
    row=ATSReport(user_id=user.id,resume_id=resume_id,mode=mode,score=report["score"],report=report,source_text=str(body.get("text") or body.get("resumeText") or "")[:100000],job_description=str(body.get("jobDescription") or "")[:50000])
    db.add(row); db.commit(); db.refresh(row); report["reportId"]=str(row.id)

@router.get("/ats/reports")
def list_ats_reports(db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    from app.models.entities import ATSReport
    rows=db.query(ATSReport).filter_by(user_id=user.id).order_by(ATSReport.created_at.desc()).limit(200).all()
    return [{"id":str(r.id),"resumeId":str(r.resume_id) if r.resume_id else None,"mode":r.mode,"score":r.score,"createdAt":r.created_at.isoformat(),"report":r.report} for r in rows]

@router.get("/ats/reports/{report_id}/export")
def export_ats_report(report_id:str,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    from app.models.entities import ATSReport
    try: rid=UUID(report_id)
    except Exception: raise HTTPException(404,"Report not found")
    row=db.query(ATSReport).filter_by(id=rid,user_id=user.id).first()
    if not row: raise HTTPException(404,"Report not found")
    import json
    return Response(json.dumps(row.report,indent=2),media_type="application/json",headers={"Content-Disposition":f'attachment; filename="ats-report-{row.id}.json"',"Cache-Control":"private, no-store"})

@router.delete("/ats/reports/{report_id}",status_code=204)
def delete_ats_report(report_id:str,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    from app.models.entities import ATSReport
    try: rid=UUID(report_id)
    except Exception: raise HTTPException(404,"Report not found")
    row=db.query(ATSReport).filter_by(id=rid,user_id=user.id).first()
    if not row: raise HTTPException(404,"Report not found")
    db.delete(row); db.commit()
