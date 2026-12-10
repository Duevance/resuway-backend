import uuid, json
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Header, Request
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from app.database.session import get_db
from app.auth.dependencies import get_current_user
from app.models.entities import User
from app.models.billing import Plan, PlanPrice, Order, Payment, Refund, LedgerEntry, WebhookEvent, Entitlement, Subscription
from app.services.payments import create_order, verify_checkout_signature, verify_webhook_signature

router=APIRouter(prefix="/billing",tags=["Billing"])
@router.get("/plans")
def plans(db:Session=Depends(get_db)):
    rows=db.query(Plan).filter_by(active=True).all()
    return [{"id":str(p.id),"code":p.code,"name":p.name,"description":p.description,"prices":[{"id":str(x.id),"currency":x.currency,"amountMinor":x.amount_minor,"interval":x.interval} for x in db.query(PlanPrice).filter_by(plan_id=p.id,active=True).all()]} for p in rows]

@router.post("/orders",status_code=201)
def order_create(payload:dict, db:Session=Depends(get_db), user:User=Depends(get_current_user)):
    key=payload.get("idempotencyKey")
    if not key: raise HTTPException(422,"idempotencyKey is required")
    existing=db.query(Order).filter_by(idempotency_key=f"{user.id}:{key}").first()
    if existing: return {"orderId":str(existing.id),"providerOrderId":existing.provider_order_id,"amountMinor":existing.amount_minor,"currency":existing.currency,"status":existing.status}
    price=db.query(PlanPrice).filter_by(id=payload.get("planPriceId"),active=True).first()
    if not price: raise HTTPException(404,"Active plan price not found")
    if price.interval!="one_time": raise HTTPException(422,"Use the subscription endpoint for recurring plan prices")
    provider=create_order(price.amount_minor,price.currency,f"u{user.id.hex[:12]}-{uuid.uuid4().hex[:12]}")
    row=Order(user_id=user.id,plan_price_id=price.id,provider="razorpay",provider_order_id=provider["id"],amount_minor=price.amount_minor,currency=price.currency,status="created",idempotency_key=f"{user.id}:{key}")
    db.add(row); db.commit(); db.refresh(row)
    return {"orderId":str(row.id),"providerOrderId":row.provider_order_id,"amountMinor":row.amount_minor,"currency":row.currency,"keyId":__import__("app.core.config",fromlist=["settings"]).settings.razorpay_key_id}

@router.post("/verify")
def verify(payload:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    order=db.query(Order).filter_by(provider_order_id=payload.get("razorpayOrderId"),user_id=user.id).with_for_update().first()
    if not order: raise HTTPException(404,"Order not found")
    if order.status=="paid": return {"status":"paid"}
    payment_id=payload.get("razorpayPaymentId"); sig=payload.get("razorpaySignature")
    if not payment_id or not sig or not verify_checkout_signature(order.provider_order_id,payment_id,sig):
        raise HTTPException(400,"Payment signature verification failed")
    client=__import__("app.services.payments",fromlist=["razorpay_client"]).razorpay_client()
    try: remote=client.payment.fetch(payment_id)
    except Exception: raise HTTPException(502,"Unable to verify payment with Razorpay")
    if remote.get("order_id")!=order.provider_order_id or int(remote.get("amount",-1))!=order.amount_minor or remote.get("currency")!=order.currency or remote.get("status") not in ("captured","authorized"):
        raise HTTPException(409,"Provider payment does not match order")
    payment=Payment(order_id=order.id,user_id=user.id,provider_payment_id=payment_id,amount_minor=order.amount_minor,currency=order.currency,status="captured" if remote.get("status")=="captured" else "authorized",captured_at=datetime.now(timezone.utc),provider_payload={"status":remote.get("status")})
    db.add(payment); order.status="paid" if payment.status=="captured" else "authorized"
    db.add(LedgerEntry(user_id=user.id,transaction_type="payment",reference_type="payment",reference_id=payment_id,currency=order.currency,amount_minor=order.amount_minor,direction="credit",idempotency_key=f"payment:{payment_id}",details={}))
    if order.plan_price_id and payment.status=="captured":
        price=db.get(PlanPrice,order.plan_price_id); plan=db.get(Plan,price.plan_id)
        # Grant configured plan features only; no feature assumptions or hardcoded pricing.
        for feature,limit in (plan.metadata_json or {}).get("features",{}).items():
            db.add(Entitlement(user_id=user.id,plan_id=plan.id,feature=feature,source_type="order",source_id=str(order.id),quantity=int(limit) if isinstance(limit,int) else 1,starts_at=datetime.now(timezone.utc)))
    try: db.commit()
    except IntegrityError: db.rollback(); raise HTTPException(409,"Payment already processed")
    return {"status":order.status}



@router.post("/subscriptions",status_code=201)
def create_subscription(payload:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    price=db.query(PlanPrice).filter_by(id=payload.get("planPriceId"),active=True).first()
    if not price or price.interval not in ("monthly","annual"): raise HTTPException(422,"A monthly or annual plan price is required")
    from app.core.config import settings
    if payload.get("international") and not settings.razorpay_international_recurring_enabled: raise HTTPException(403,"International recurring payments are not enabled for this merchant")
    if not price.provider_price_id: raise HTTPException(503,"Razorpay plan ID is not configured for this price")
    try:
        remote=__import__("app.services.payments",fromlist=["razorpay_client"]).razorpay_client().subscription.create({"plan_id":price.provider_price_id,"total_count":int(payload.get("totalCount",120)),"quantity":1,"customer_notify":1,"notes":{"user_id":str(user.id),"plan_id":str(price.plan_id)}})
    except Exception: raise HTTPException(502,"Razorpay subscription creation failed")
    row=Subscription(user_id=user.id,plan_id=price.plan_id,provider_subscription_id=remote["id"],status=remote.get("status","created"),metadata_json={"planPriceId":str(price.id)})
    db.add(row); db.commit(); db.refresh(row)
    return {"id":str(row.id),"providerSubscriptionId":row.provider_subscription_id,"status":row.status,"shortUrl":remote.get("short_url")}

@router.post("/subscriptions/{subscription_id}/cancel")
def cancel_subscription(subscription_id:str,payload:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    row=db.query(Subscription).filter_by(id=subscription_id,user_id=user.id).with_for_update().first()
    if not row: raise HTTPException(404,"Subscription not found")
    if row.status in ("cancelled","completed","expired"): return {"status":row.status}
    try: remote=__import__("app.services.payments",fromlist=["razorpay_client"]).razorpay_client().subscription.cancel(row.provider_subscription_id,bool(payload.get("atCycleEnd",True)))
    except Exception: raise HTTPException(502,"Razorpay cancellation failed")
    row.status=remote.get("status",row.status); row.cancel_at_period_end=bool(payload.get("atCycleEnd",True)); db.commit()
    return {"status":row.status,"cancelAtPeriodEnd":row.cancel_at_period_end}

@router.post("/subscriptions/{subscription_id}/pause")
def pause_subscription(subscription_id:str,payload:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    row=db.query(Subscription).filter_by(id=subscription_id,user_id=user.id).first()
    if not row: raise HTTPException(404,"Subscription not found")
    try:
        remote=__import__("app.services.payments",fromlist=["razorpay_client"]).razorpay_client().subscription.pause(row.provider_subscription_id,{"pause_at":payload.get("pauseAt","now")})
    except Exception: raise HTTPException(502,"Razorpay pause request failed")
    row.status=remote.get("status","paused"); db.commit()
    return {"status":row.status}

@router.post("/subscriptions/{subscription_id}/resume")
def resume_subscription(subscription_id:str,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    row=db.query(Subscription).filter_by(id=subscription_id,user_id=user.id).first()
    if not row: raise HTTPException(404,"Subscription not found")
    try:
        remote=__import__("app.services.payments",fromlist=["razorpay_client"]).razorpay_client().subscription.resume(row.provider_subscription_id,{"resume_at":"now"})
    except Exception: raise HTTPException(502,"Razorpay resume request failed")
    row.status=remote.get("status","active"); db.commit()
    return {"status":row.status}

@router.post("/subscriptions/{subscription_id}/change-plan")
def change_subscription_plan(subscription_id:str,payload:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    row=db.query(Subscription).filter_by(id=subscription_id,user_id=user.id).with_for_update().first()
    if not row: raise HTTPException(404,"Subscription not found")
    price=db.query(PlanPrice).filter_by(id=payload.get("planPriceId"),active=True).first()
    if not price or price.interval not in ("monthly","annual") or not price.provider_price_id: raise HTTPException(422,"Valid recurring plan price with Razorpay plan ID is required")
    try:
        remote=__import__("app.services.payments",fromlist=["razorpay_client"]).razorpay_client().subscription.update(row.provider_subscription_id,{"plan_id":price.provider_price_id,"schedule_change_at":payload.get("scheduleChangeAt","now")})
    except Exception: raise HTTPException(502,"Razorpay subscription plan change failed")
    row.plan_id=price.plan_id; row.metadata_json={**(row.metadata_json or {}),"planPriceId":str(price.id)}; row.status=remote.get("status",row.status); db.commit()
    return {"status":row.status,"planId":str(row.plan_id)}

@router.post("/payments/{payment_id}/refund",status_code=201)
def refund_payment(payment_id:str,payload:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    payment=db.query(Payment).filter_by(id=payment_id,user_id=user.id,status="captured").with_for_update().first()
    if not payment: raise HTTPException(404,"Captured payment not found")
    amount=int(payload.get("amountMinor") or payment.amount_minor)
    if amount<=0: raise HTTPException(422,"Refund amount must be positive")
    refunded=sum(x.amount_minor for x in db.query(Refund).filter_by(payment_id=payment.id).filter(Refund.status.in_(["pending","processed"])).all())
    if refunded+amount>payment.amount_minor: raise HTTPException(409,"Refund exceeds captured amount")
    key=payload.get("idempotencyKey")
    if not key: raise HTTPException(422,"idempotencyKey is required")
    idem=f"{user.id}:{key}"
    old=db.query(Refund).filter_by(idempotency_key=idem).first()
    if old: return {"id":str(old.id),"status":old.status}
    try: remote=__import__("app.services.payments",fromlist=["razorpay_client"]).razorpay_client().payment.refund(payment.provider_payment_id,{"amount":amount})
    except Exception: raise HTTPException(502,"Razorpay refund request failed")
    row=Refund(payment_id=payment.id,provider_refund_id=remote.get("id"),amount_minor=amount,status=remote.get("status","pending"),idempotency_key=idem)
    db.add(row); db.flush()
    db.add(LedgerEntry(user_id=user.id,transaction_type="refund",reference_type="refund",reference_id=remote.get("id",""),currency=payment.currency,amount_minor=amount,direction="debit",idempotency_key=f"refund:{remote.get('id')}",details={"status":row.status}))
    if row.status in ("processed","completed") and refunded+amount>=payment.amount_minor:
        order=db.get(Order,payment.order_id)
        db.query(Entitlement).filter_by(user_id=user.id,source_type="order",source_id=str(order.id)).filter(Entitlement.revoked_at.is_(None)).update({"revoked_at":datetime.now(timezone.utc)},synchronize_session=False)
    db.commit(); return {"id":str(row.id),"providerRefundId":row.provider_refund_id,"status":row.status}

@router.get("/history")
def history(db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    return [{"id":str(p.id),"amountMinor":p.amount_minor,"currency":p.currency,"status":p.status,"providerPaymentId":p.provider_payment_id,"createdAt":p.created_at.isoformat()} for p in db.query(Payment).filter_by(user_id=user.id).order_by(Payment.created_at.desc()).limit(100).all()]

@router.post("/webhooks/razorpay")
async def razorpay_webhook(request:Request, db:Session=Depends(get_db), signature:str|None=Header(default=None,alias="X-Razorpay-Signature")):
    raw=await request.body()
    if not signature or not verify_webhook_signature(raw,signature): raise HTTPException(400,"Invalid webhook signature")
    try: payload=json.loads(raw); event_id=request.headers.get("X-Razorpay-Event-Id") or payload.get("event_id")
    except Exception: raise HTTPException(400,"Invalid webhook payload")
    if not event_id: raise HTTPException(400,"Missing webhook event identifier")
    event_type=payload.get("event","unknown")
    event=WebhookEvent(provider="razorpay",event_id=event_id,event_type=event_type,payload=payload,status="received")
    db.add(event)
    try: db.commit()
    except IntegrityError: db.rollback(); return {"received":True,"duplicate":True}
    # Apply only provider-authenticated events; unique provider references make retries safe.
    entity=(payload.get("payload") or {})
    payment_entity=((entity.get("payment") or {}).get("entity") or {})
    subscription_entity=((entity.get("subscription") or {}).get("entity") or {})
    payment_link_entity=((entity.get("payment_link") or {}).get("entity") or {})
    if payment_entity.get("id"):
        payment=db.query(Payment).filter_by(provider_payment_id=payment_entity["id"]).with_for_update().first()
        if not payment:
            provider_order_id=payment_entity.get("order_id")
            if not provider_order_id and event_type=="payment_link.paid":
                provider_order_id=payment_link_entity.get("id")
            order=db.query(Order).filter_by(provider_order_id=provider_order_id).with_for_update().first() if provider_order_id else None
            if order and event_type in ("payment.captured","order.paid","payment.authorized","payment_link.paid"):
                if int(payment_entity.get("amount",order.amount_minor))!=order.amount_minor or payment_entity.get("currency",order.currency)!=order.currency:
                    event.status="rejected"; event.processed_at=datetime.now(timezone.utc); db.commit()
                    return {"received":True,"processed":False,"reason":"Payment amount or currency did not match the order"}
                payment=Payment(order_id=order.id,user_id=order.user_id,provider_payment_id=payment_entity["id"],amount_minor=int(payment_entity.get("amount",order.amount_minor)),currency=payment_entity.get("currency",order.currency),status="captured" if event_type!="payment.authorized" else "authorized",captured_at=datetime.now(timezone.utc) if event_type!="payment.authorized" else None,provider_payload={"source":"webhook"})
                db.add(payment); db.flush()
                order.status="paid" if payment.status=="captured" else "authorized"
                if payment.status=="captured":
                    db.add(LedgerEntry(user_id=order.user_id,transaction_type="payment",reference_type="payment",reference_id=payment_entity["id"],currency=order.currency,amount_minor=order.amount_minor,direction="credit",idempotency_key=f"payment:{payment_entity['id']}",details={"source":"webhook"}))
                    if order.plan_price_id:
                        price=db.get(PlanPrice,order.plan_price_id); plan=db.get(Plan,price.plan_id)
                        for feature,quantity in (plan.metadata_json or {}).get("features",{}).items():
                            db.add(Entitlement(user_id=order.user_id,plan_id=plan.id,feature=feature,source_type="order",source_id=str(order.id),quantity=int(quantity) if isinstance(quantity,int) else 1,starts_at=datetime.now(timezone.utc)))
        if payment:
            if event_type in ("payment.captured","order.paid"):
                was_captured=payment.status=="captured"
                payment.status="captured"
                order=db.get(Order,payment.order_id); order.status="paid"
                if not was_captured and not db.query(LedgerEntry).filter_by(idempotency_key=f"payment:{payment.provider_payment_id}").first():
                    db.add(LedgerEntry(user_id=payment.user_id,transaction_type="payment",reference_type="payment",reference_id=payment.provider_payment_id,currency=payment.currency,amount_minor=payment.amount_minor,direction="credit",idempotency_key=f"payment:{payment.provider_payment_id}",details={"source":"webhook"}))
                    if order.plan_price_id:
                        price=db.get(PlanPrice,order.plan_price_id); plan=db.get(Plan,price.plan_id)
                        for feature,quantity in (plan.metadata_json or {}).get("features",{}).items():
                            if not db.query(Entitlement).filter_by(user_id=payment.user_id,feature=feature,source_type="order",source_id=str(order.id)).first():
                                db.add(Entitlement(user_id=payment.user_id,plan_id=plan.id,feature=feature,source_type="order",source_id=str(order.id),quantity=int(quantity) if isinstance(quantity,int) else 1,starts_at=datetime.now(timezone.utc)))
            elif event_type in ("payment.failed",):
                payment.status="failed"
                order=db.get(Order,payment.order_id); order.status="failed"
    if subscription_entity.get("id"):
        sub=db.query(Subscription).filter_by(provider_subscription_id=subscription_entity["id"]).with_for_update().first()
        if sub:
            mapped={"subscription.activated":"active","subscription.charged":"active","subscription.cancelled":"cancelled","subscription.halted":"halted","subscription.completed":"completed","subscription.paused":"paused","subscription.resumed":"active"}
            if event_type in mapped: sub.status=mapped[event_type]
            if subscription_entity.get("current_end"):
                sub.current_period_end=datetime.fromtimestamp(int(subscription_entity["current_end"]),timezone.utc)
            if event_type=="subscription.charged" and payment_entity.get("id") and not db.query(LedgerEntry).filter_by(idempotency_key=f"subscription-charge:{payment_entity['id']}").first():
                db.add(LedgerEntry(user_id=sub.user_id,transaction_type="subscription_charge",reference_type="provider_payment",reference_id=payment_entity["id"],currency=payment_entity.get("currency","INR"),amount_minor=int(payment_entity.get("amount",0)),direction="credit",idempotency_key=f"subscription-charge:{payment_entity['id']}",details={"subscriptionId":str(sub.id)}))
            if event_type in ("subscription.activated","subscription.charged","subscription.resumed"):
                plan=db.get(Plan,sub.plan_id)
                period_end=sub.current_period_end
                for feature,quantity in (plan.metadata_json or {}).get("features",{}).items():
                    existing=db.query(Entitlement).filter_by(user_id=sub.user_id,feature=feature,source_type="subscription",source_id=str(sub.id)).first()
                    if existing:
                        existing.revoked_at=None; existing.expires_at=period_end
                    else:
                        db.add(Entitlement(user_id=sub.user_id,plan_id=plan.id,feature=feature,source_type="subscription",source_id=str(sub.id),quantity=int(quantity) if isinstance(quantity,int) else 1,starts_at=datetime.now(timezone.utc),expires_at=period_end))
            elif event_type in ("subscription.cancelled","subscription.halted","subscription.completed"):
                # Keep access until paid-through period end; immediate revocation is not inferred.
                pass
    if event_type=="refund.processed" and payment_entity.get("id"):
        refund_entity=((entity.get("refund") or {}).get("entity") or {})
        if refund_entity.get("id"):
            refund=db.query(Refund).filter_by(provider_refund_id=refund_entity["id"]).first()
            if refund:
                refund.status="processed"
                payment=db.get(Payment,refund.payment_id)
                total=db.query(Refund).filter_by(payment_id=payment.id).filter(Refund.status.in_(["processed","completed"])).with_entities(__import__("sqlalchemy").func.sum(Refund.amount_minor)).scalar() or 0
                if total>=payment.amount_minor:
                    order=db.get(Order,payment.order_id)
                    db.query(Entitlement).filter_by(user_id=payment.user_id,source_type="order",source_id=str(order.id)).filter(Entitlement.revoked_at.is_(None)).update({"revoked_at":datetime.now(timezone.utc)},synchronize_session=False)
    event.status="processed"; event.processed_at=datetime.now(timezone.utc); db.commit()
    return {"received":True,"processed":True}

# Frontend-compatible read endpoints. Billing state is derived from persisted
# Razorpay subscriptions/payments; a user without a subscription is on Free.
@router.get("/subscription")
def get_subscription(db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    row=db.query(Subscription).filter(Subscription.user_id==user.id,Subscription.status.in_(["active","past_due","cancelled","canceled","paused","halted"])).order_by(Subscription.created_at.desc()).first()
    if not row:
        credits=db.query(Entitlement).filter_by(user_id=user.id,feature="single_application").filter(Entitlement.revoked_at.is_(None)).all()
        return {"plan":"free","status":"active","singleCredits":sum(max(0,int(x.quantity or 0)) for x in credits),"usage":[]}
    plan=db.get(Plan,row.plan_id)
    code=(plan.code if plan else "free").lower()
    plan_code=code if code in ("free","single","plus") else "free"
    interval=(row.metadata_json or {}).get("interval")
    if interval not in ("monthly","annual"): interval=None
    credits=db.query(Entitlement).filter_by(user_id=user.id,feature="single_application").filter(Entitlement.revoked_at.is_(None)).all()
    normalized_status={"cancelled":"canceled","created":"none","authenticated":"none","paused":"past_due"}.get(row.status,row.status)
    if normalized_status not in ("active","past_due","canceled","none"): normalized_status="none"
    return {"plan":plan_code,"status":normalized_status,
            "interval":interval,"renewsAt":row.current_period_end.isoformat() if row.current_period_end else None,
            "cancelAtPeriodEnd":bool(row.cancel_at_period_end),"singleCredits":sum(max(0,int(x.quantity or 0)) for x in credits),"usage":[]}

@router.get("/invoices")
def get_invoices(db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    rows=db.query(Payment).filter_by(user_id=user.id).order_by(Payment.created_at.desc()).limit(100).all()
    return [{"id":str(row.id),"date":row.created_at.isoformat(),"description":"Resuway plan payment",
             "amount":row.amount_minor/100,"currency":row.currency,
             "status":"paid" if row.status=="captured" else "open" if row.status in ("authorized","created") else "void"}
            for row in rows]

@router.post("/checkout")
def frontend_checkout(payload:dict,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    """Create a Razorpay-hosted subscription checkout for configured recurring plans."""
    plan_code=str(payload.get("plan") or "").lower()
    interval=str(payload.get("interval") or "monthly").lower()
    if plan_code not in ("single","plus") or interval not in ("monthly","annual","one_time"):
        raise HTTPException(422,"Choose a supported plan and billing interval")
    if plan_code=="single": interval="one_time"
    elif interval=="one_time": raise HTTPException(422,"Plus requires a monthly or annual interval")
    plan=db.query(Plan).filter_by(code=plan_code,active=True).first()
    if not plan: raise HTTPException(503,"Billing plan is not configured in the database")
    price=db.query(PlanPrice).filter_by(plan_id=plan.id,interval=interval,active=True).first()
    if not price:
        raise HTTPException(503,"The selected plan price is not configured in the billing database")
    from app.core.config import settings
    if not settings.razorpay_key_id or not settings.razorpay_key_secret:
        raise HTTPException(503,"Razorpay is not configured. Add RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET to the backend environment.")
    client=__import__("app.services.payments",fromlist=["razorpay_client"]).razorpay_client()
    if plan_code=="single":
        # Razorpay Payment Links provide the hosted redirect expected by the UI.
        try:
            reference=uuid.uuid4().hex[:32]
            remote=client.payment_link.create({"amount":price.amount_minor,"currency":price.currency,"description":"Resuway Single Application","reference_id":reference,"customer_notify":{"email":True},"notes":{"user_id":str(user.id),"plan_id":str(plan.id),"plan_price_id":str(price.id)}})
        except Exception as exc:
            raise HTTPException(502,"Razorpay payment link could not be created") from exc
        row=Order(user_id=user.id,plan_price_id=price.id,provider="razorpay",provider_order_id=remote["id"],amount_minor=price.amount_minor,currency=price.currency,status="created",idempotency_key=f"{user.id}:payment-link:{reference}")
        db.add(row); db.commit()
        if not remote.get("short_url"): raise HTTPException(502,"Razorpay did not return a hosted payment URL")
        return {"url":remote["short_url"]}
    if not price.provider_price_id:
        raise HTTPException(503,"Razorpay plan ID is missing for this billing interval")
    try:
        remote=client.subscription.create({"plan_id":price.provider_price_id,"total_count":120,"quantity":1,"customer_notify":1,"notes":{"user_id":str(user.id),"plan_id":str(plan.id)}})
    except Exception as exc:
        raise HTTPException(502,"Razorpay subscription checkout could not be created") from exc
    row=Subscription(user_id=user.id,plan_id=plan.id,provider_subscription_id=remote["id"],status=remote.get("status","created"),metadata_json={"planPriceId":str(price.id),"interval":interval})
    db.add(row); db.commit()
    short_url=remote.get("short_url")
    if not short_url: raise HTTPException(502,"Razorpay did not return a hosted checkout URL")
    return {"url":short_url}

@router.post("/portal")
def billing_portal(user:User=Depends(get_current_user)):
    # Razorpay does not provide a generic customer billing portal equivalent.
    raise HTTPException(501,"Razorpay does not provide a hosted customer portal. Use the subscription controls in Resuway.")

@router.post("/cancel")
def cancel_current_subscription(db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    row=db.query(Subscription).filter_by(user_id=user.id).order_by(Subscription.created_at.desc()).first()
    if not row: raise HTTPException(404,"No subscription is available to cancel")
    if row.status in ("cancelled","completed","expired"): return get_subscription(db,user)
    try: remote=__import__("app.services.payments",fromlist=["razorpay_client"]).razorpay_client().subscription.cancel(row.provider_subscription_id,True)
    except Exception as exc: raise HTTPException(502,"Razorpay cancellation failed") from exc
    row.status=remote.get("status",row.status); row.cancel_at_period_end=True; db.commit()
    return get_subscription(db,user)

@router.post("/resume")
def resume_current_subscription(db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    row=db.query(Subscription).filter_by(user_id=user.id).order_by(Subscription.created_at.desc()).first()
    if not row: raise HTTPException(404,"No subscription is available to resume")
    try: remote=__import__("app.services.payments",fromlist=["razorpay_client"]).razorpay_client().subscription.resume(row.provider_subscription_id,{"resume_at":"now"})
    except Exception as exc: raise HTTPException(502,"Razorpay resume request failed") from exc
    row.status=remote.get("status","active"); row.cancel_at_period_end=False; db.commit()
    return get_subscription(db,user)
