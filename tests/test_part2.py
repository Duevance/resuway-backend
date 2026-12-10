import hashlib, hmac
from datetime import datetime, timezone
from app.core.config import settings
from app.services.payments import verify_checkout_signature, verify_webhook_signature
from app.models.billing import Plan, PlanPrice, Entitlement
from app.services.entitlements import has_feature, consume
from fastapi import HTTPException
from app.main import app

def test_payment_signatures(monkeypatch):
    monkeypatch.setattr(settings,"razorpay_key_secret","test-secret")
    monkeypatch.setattr(settings,"razorpay_webhook_secret","hook-secret")
    raw=b'{"event":"payment.captured"}'
    checkout=hmac.new(b"test-secret",b"order_1|pay_1",hashlib.sha256).hexdigest()
    webhook=hmac.new(b"hook-secret",raw,hashlib.sha256).hexdigest()
    assert verify_checkout_signature("order_1","pay_1",checkout)
    assert not verify_checkout_signature("order_1","pay_1","bad")
    assert verify_webhook_signature(raw,webhook)
    assert not verify_webhook_signature(raw,bad_signature()) 

def bad_signature():
    return "invalid"

def test_entitlement_and_usage_consumption(client):
    from app.database.session import get_db
    db=app_db=client.app.dependency_overrides[get_db]()
    session=next(db)
    user=session.query(__import__("app.models.entities",fromlist=["User"]).User).first()
    plan=Plan(code="plus",name="Plus",active=True,metadata_json={})
    session.add(plan); session.flush()
    session.add(Entitlement(user_id=user.id,plan_id=plan.id,feature="resume_ai",source_type="test",source_id="1",quantity=3,starts_at=datetime.now(timezone.utc)))
    session.commit()
    assert has_feature(session,user.id,"resume_ai")
    result=consume(session,user.id,"resume_ai",1,"usage-one")
    assert result["remaining"]==2
    assert consume(session,user.id,"resume_ai",1,"usage-one")["duplicate"]
    consume(session,user.id,"resume_ai",1,"usage-two")
    consume(session,user.id,"resume_ai",1,"usage-three")
    try:
        consume(session,user.id,"resume_ai",1,"usage-four")
        assert False
    except HTTPException as exc:
        assert exc.status_code==403
    session.close()

def test_admin_routes_require_admin(client):
    assert client.get("/api/v1/admin/users").status_code==403

def test_billing_routes_fail_closed_without_credentials(client,monkeypatch):
    monkeypatch.setattr(settings,"razorpay_key_id",None)
    monkeypatch.setattr(settings,"razorpay_key_secret",None)
    assert client.post("/api/v1/billing/orders",json={"idempotencyKey":"abc","planPriceId":"00000000-0000-0000-0000-000000000001"}).status_code==404
