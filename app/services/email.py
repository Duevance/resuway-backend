import httpx
from fastapi import HTTPException
from app.core.config import settings
async def send_email(to:str,subject:str,html:str)->str:
    if not settings.resend_api_key: raise HTTPException(503,"Resend is not configured")
    async with httpx.AsyncClient(timeout=20) as client:
        r=await client.post("https://api.resend.com/emails",headers={"Authorization":f"Bearer {settings.resend_api_key}","Content-Type":"application/json"},json={"from":settings.resend_from_email,"to":[to],"subject":subject,"html":html})
        if r.status_code>=400: raise HTTPException(502,"Email provider rejected delivery")
        return r.json().get("id","")
