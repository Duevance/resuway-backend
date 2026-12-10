from datetime import datetime, timezone
from sqlalchemy import func
from sqlalchemy.orm import Session
from fastapi import HTTPException
from app.models.billing import Entitlement, UsageRecord
from app.models.entities import User

def consume(db:Session,user_id,feature:str,limit:int,idempotency_key:str,quantity:int=1):
    if quantity<1: raise HTTPException(422,"quantity must be positive")
    key=f"{user_id}:{idempotency_key}"
    old=db.query(UsageRecord).filter_by(idempotency_key=key).first()
    if old: return {"consumed":old.quantity,"duplicate":True}
    # Serializes quota checks for this account on PostgreSQL; transaction owner
    # commits after consume() returns. Unique idempotency key is the final guard.
    db.query(User).filter(User.id==user_id).with_for_update().first()
    now=datetime.now(timezone.utc)
    ent=db.query(Entitlement).filter(Entitlement.user_id==user_id,Entitlement.feature==feature,Entitlement.revoked_at.is_(None),Entitlement.starts_at<=now).filter((Entitlement.expires_at.is_(None))|(Entitlement.expires_at>now)).first()
    allowed=max(limit,ent.quantity if ent else 0)
    used=db.query(func.coalesce(func.sum(UsageRecord.quantity),0)).filter_by(user_id=user_id,feature=feature,period_key=now.strftime("%Y-%m")).scalar() or 0
    if used+quantity>allowed: raise HTTPException(403,"Usage limit reached")
    row=UsageRecord(user_id=user_id,feature=feature,quantity=quantity,period_key=now.strftime("%Y-%m"),idempotency_key=key,details={})
    db.add(row); db.flush()
    return {"consumed":quantity,"remaining":allowed-used-quantity,"duplicate":False}

def has_feature(db:Session,user_id,feature:str)->bool:
    now=datetime.now(timezone.utc)
    return db.query(Entitlement.id).filter(Entitlement.user_id==user_id,Entitlement.feature==feature,Entitlement.revoked_at.is_(None),Entitlement.starts_at<=now).filter((Entitlement.expires_at.is_(None))|(Entitlement.expires_at>now)).first() is not None
