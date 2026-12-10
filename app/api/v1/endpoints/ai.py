from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.database.session import get_db
from app.auth.dependencies import get_current_user
from app.models.entities import User, CareerRecord
from app.models.billing import AIUsage
from app.services.ai import generate_grounded
router=APIRouter(prefix="/ai",tags=["AI"])
@router.post("/{feature}")
async def ai_feature(feature:str,payload:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    allowed={"resume-improvement","resume-tailoring","cover-letter","job-analysis","job-matching","truthguard","interview-questions","interview-evaluation","career-roadmap","linkedin-improvement","portfolio-improvement"}
    if feature not in allowed:
        from fastapi import HTTPException
        raise HTTPException(404,"AI feature not found")
    from fastapi import HTTPException
    from app.services.truthguard import validate_claims
    instruction=str(payload.get("instruction") or payload.get("content") or "").strip()
    if not instruction or len(instruction)>20000:
        raise HTTPException(422,"A non-empty instruction of at most 20,000 characters is required")
    records=db.query(CareerRecord).filter_by(user_id=user.id,status="active").limit(300).all()
    facts=[f"{r.category}: {r.title or ''}. {r.position or ''}. {r.organization or ''}. {r.start_date or ''} - {r.end_date or ''}. {r.description or ''}. {r.data or {}}" for r in records]
    source_text=str(payload.get("sourceText") or "").strip()
    if len(source_text)>100000: raise HTTPException(422,"Source resume text exceeds 100,000 characters")
    if source_text: facts.append("Current resume content (user-provided source; not independently verified):\n"+source_text)
    result=await generate_grounded(feature,instruction,facts)
    output=result["output"]
    if isinstance(output,dict):
        generated=str(output.get("content") or "")
        guard=validate_claims(generated,facts)
        output["truthGuard"]={**guard,"requiresUserReview":True,"autoApplied":False}
        output["reviewRequired"]=True
    db.add(AIUsage(user_id=user.id,provider=result["provider"],model=result["model"],feature=feature,input_tokens=result["inputTokens"],output_tokens=result["outputTokens"],estimated_cost=0,status="succeeded",request_id=result["requestId"]))
    db.commit()
    return result["output"]
