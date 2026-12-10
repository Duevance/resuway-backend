import asyncio
from app.tasks.celery_app import celery_app
from app.database.session import SessionLocal
from app.models.billing import BackgroundTask, EmailDelivery, Order, Payment, LedgerEntry, PlanPrice, Plan, Entitlement, Subscription
from app.services.email import send_email
from app.core.config import settings
from datetime import datetime, timezone

@celery_app.task(bind=True,autoretry_for=(Exception,),retry_backoff=True,retry_jitter=True,max_retries=5)
def deliver_email(self,recipient:str,subject:str,html:str,template:str,idempotency_key:str):
    db=SessionLocal()
    try:
        row=db.query(EmailDelivery).filter_by(idempotency_key=idempotency_key).first()
        if row and row.status=="sent": return {"status":"duplicate","providerMessageId":row.provider_message_id}
        if not row:
            row=EmailDelivery(idempotency_key=idempotency_key,recipient=recipient,template=template,status="queued")
            db.add(row); db.commit()
        message_id=asyncio.run(send_email(recipient,subject,html))
        row.status="sent"; row.provider_message_id=message_id; db.commit()
        return {"status":"sent","providerMessageId":message_id}
    except Exception:
        db.rollback()
        row=db.query(EmailDelivery).filter_by(idempotency_key=idempotency_key).first()
        if row: row.status="failed"; row.error_summary="Provider delivery failed"; db.commit()
        raise
    finally: db.close()

@celery_app.task(bind=True,autoretry_for=(Exception,),retry_backoff=True,retry_jitter=True,max_retries=5)
def record_task(self,task_name:str,payload:dict):
    db=SessionLocal()
    try:
        row=db.query(BackgroundTask).filter_by(task_id=self.request.id).first()
        if row and row.status=="succeeded": return {"status":"duplicate"}
        if not row: row=BackgroundTask(task_id=self.request.id,task_name=task_name,status="running"); db.add(row)
        row.attempts+=1; db.commit()
        row.status="succeeded"; db.commit()
        return {"status":"succeeded"}
    except Exception:
        db.rollback()
        row=db.query(BackgroundTask).filter_by(task_id=self.request.id).first()
        if row: row.status="failed"; row.error_summary="Task execution failed"; db.commit()
        raise
    finally: db.close()

@celery_app.task
def reconcile_pending():
    if not settings.razorpay_key_id or not settings.razorpay_key_secret:
        return {"status":"skipped","reason":"Razorpay is not configured"}
    from app.services.payments import razorpay_client
    db=SessionLocal(); reconciled=0
    try:
        client=razorpay_client()
        for order in db.query(Order).filter(Order.status.in_(["created","authorized"])).limit(100).all():
            remote=client.order.payments(order.provider_order_id)
            for item in remote.get("items",[]):
                if item.get("status")!="captured": continue
                payment=db.query(Payment).filter_by(provider_payment_id=item["id"]).first()
                if not payment:
                    payment=Payment(order_id=order.id,user_id=order.user_id,provider_payment_id=item["id"],amount_minor=int(item["amount"]),currency=item["currency"],status="captured",captured_at=datetime.now(timezone.utc),provider_payload={"source":"reconciliation"})
                    db.add(payment); db.flush()
                    db.add(LedgerEntry(user_id=order.user_id,transaction_type="payment",reference_type="payment",reference_id=item["id"],currency=order.currency,amount_minor=order.amount_minor,direction="credit",idempotency_key=f"payment:{item['id']}",details={"source":"reconciliation"}))
                    if order.plan_price_id:
                        price=db.get(PlanPrice,order.plan_price_id); plan=db.get(Plan,price.plan_id)
                        for feature,quantity in (plan.metadata_json or {}).get("features",{}).items():
                            db.add(Entitlement(user_id=order.user_id,plan_id=plan.id,feature=feature,source_type="order",source_id=str(order.id),quantity=int(quantity) if isinstance(quantity,int) else 1,starts_at=datetime.now(timezone.utc)))
                    order.status="paid"; reconciled+=1
        for sub in db.query(Subscription).filter(Subscription.status.in_(["created","authenticated","active","pending"])).limit(100).all():
            try:
                remote=client.subscription.fetch(sub.provider_subscription_id)
                sub.status=remote.get("status",sub.status)
                if remote.get("current_end"): sub.current_period_end=datetime.fromtimestamp(int(remote["current_end"]),timezone.utc)
            except Exception:
                continue
        db.commit()
        return {"status":"completed","reconciledPayments":reconciled}
    except Exception:
        db.rollback(); raise
    finally: db.close()
