import hashlib, hmac, json
from fastapi import HTTPException
from app.core.config import settings

def razorpay_client():
    if not settings.razorpay_key_id or not settings.razorpay_key_secret:
        raise HTTPException(503, "Razorpay is not configured")
    try:
        import razorpay
    except ImportError as exc:
        raise HTTPException(503, "Razorpay SDK is unavailable") from exc
    return razorpay.Client(auth=(settings.razorpay_key_id, settings.razorpay_key_secret))

def verify_checkout_signature(order_id: str, payment_id: str, signature: str) -> bool:
    if not settings.razorpay_key_secret: return False
    expected=hmac.new(settings.razorpay_key_secret.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)

def verify_webhook_signature(raw_body: bytes, signature: str) -> bool:
    secret=settings.razorpay_webhook_secret
    if not secret: return False
    expected=hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)

def create_order(amount_minor: int, currency: str, receipt: str):
    if amount_minor <= 0 or len(currency)!=3: raise HTTPException(422,"Invalid amount or currency")
    return razorpay_client().order.create({"amount":amount_minor,"currency":currency.upper(),"receipt":receipt,"payment_capture":1})
