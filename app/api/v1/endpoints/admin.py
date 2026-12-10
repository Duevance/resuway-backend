from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from app.database.session import get_db
from app.auth.dependencies import require_admin
from app.models.entities import User, AuditEvent
from app.models.billing import Plan, PlanPrice, Payment, Subscription, WebhookEvent, AIUsage, BackgroundTask, AdminAuditEvent, SecurityEvent
router=APIRouter(prefix="/admin",tags=["Administration"])
def audit(db,admin,action,target,target_id,details=None):
    db.add(AdminAuditEvent(admin_user_id=admin.id,action=action,target_type=target,target_id=str(target_id) if target_id else None,details=details or {}))
@router.get("/users")
def users(q:str|None=None,page:int=Query(1,ge=1),db:Session=Depends(get_db),admin:User=Depends(require_admin)):
    query=db.query(User)
    if q: query=query.filter(User.email.ilike(f"%{q}%"))
    return {"items":[{"id":str(x.id),"email":x.email,"status":x.status,"role":x.role,"createdAt":x.created_at.isoformat()} for x in query.order_by(User.created_at.desc()).offset((page-1)*50).limit(50).all()]}
@router.patch("/users/{user_id}/status")
def set_user_status(user_id:str,payload:dict,db:Session=Depends(get_db),admin:User=Depends(require_admin)):
    u=db.get(User,user_id)
    if not u: raise HTTPException(404,"User not found")
    status=payload.get("status")
    if status not in ("active","suspended","restricted"): raise HTTPException(422,"Unsupported account status")
    u.status=status; audit(db,admin,"user.status_changed","user",u.id,{"status":status}); db.commit()
    return {"id":str(u.id),"status":u.status}
@router.get("/payments")
def payments(db:Session=Depends(get_db),admin:User=Depends(require_admin)):
    return [{"id":str(p.id),"userId":str(p.user_id),"providerPaymentId":p.provider_payment_id,"amountMinor":p.amount_minor,"currency":p.currency,"status":p.status} for p in db.query(Payment).order_by(Payment.created_at.desc()).limit(200).all()]
@router.get("/subscriptions")
def subscriptions(db:Session=Depends(get_db),admin:User=Depends(require_admin)):
    return [{"id":str(s.id),"userId":str(s.user_id),"providerId":s.provider_subscription_id,"status":s.status} for s in db.query(Subscription).order_by(Subscription.created_at.desc()).limit(200).all()]
@router.get("/webhooks")
def webhooks(db:Session=Depends(get_db),admin:User=Depends(require_admin)):
    return [{"id":str(e.id),"eventId":e.event_id,"type":e.event_type,"status":e.status} for e in db.query(WebhookEvent).order_by(WebhookEvent.created_at.desc()).limit(200).all()]
@router.get("/ai-usage")
def ai_usage(db:Session=Depends(get_db),admin:User=Depends(require_admin)):
    return [{"userId":str(x.user_id),"provider":x.provider,"model":x.model,"feature":x.feature,"inputTokens":x.input_tokens,"outputTokens":x.output_tokens,"estimatedCost":x.estimated_cost} for x in db.query(AIUsage).order_by(AIUsage.created_at.desc()).limit(500).all()]
@router.get("/tasks")
def tasks(db:Session=Depends(get_db),admin:User=Depends(require_admin)):
    return [{"taskId":x.task_id,"name":x.task_name,"status":x.status,"attempts":x.attempts} for x in db.query(BackgroundTask).order_by(BackgroundTask.created_at.desc()).limit(200).all()]
@router.post("/plans",status_code=201)
def create_plan(payload:dict,db:Session=Depends(get_db),admin:User=Depends(require_admin)):
    if not payload.get("code") or not payload.get("name"): raise HTTPException(422,"code and name are required")
    p=Plan(code=payload["code"],name=payload["name"],description=payload.get("description"),metadata_json=payload.get("features",{})); db.add(p); db.flush()
    for price in payload.get("prices",[]): db.add(PlanPrice(plan_id=p.id,currency=price["currency"].upper(),amount_minor=int(price["amountMinor"]),interval=price.get("interval","one_time"),provider_price_id=price.get("providerPlanId")))
    audit(db,admin,"plan.created","plan",p.id,{"code":p.code}); db.commit(); return {"id":str(p.id),"code":p.code}
