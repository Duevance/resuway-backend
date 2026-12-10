import httpx
from fastapi import APIRouter, HTTPException, Header
from pydantic import BaseModel, EmailStr
from app.core.config import settings

router=APIRouter(prefix='/auth',tags=['Supabase Auth coordination'])
class Credentials(BaseModel):
    email: EmailStr
    password: str
    name: str | None = None
class EmailPayload(BaseModel): email: EmailStr
async def auth_request(path:str,payload:dict):
    if not settings.supabase_url or not settings.supabase_anon_key: raise HTTPException(503,'Supabase Auth is not configured')
    async with httpx.AsyncClient(timeout=15) as client:
        response=await client.post(f'{settings.supabase_url.rstrip("/")}/auth/v1/{path}',headers={'apikey':settings.supabase_anon_key,'Content-Type':'application/json'},json=payload)
    if response.status_code>=400: raise HTTPException(response.status_code,{'message':'Supabase Auth request failed','fieldErrors':response.json() if response.content else {}})
    return response.json() if response.content else {'message':'Request accepted'}
@router.post('/signup')
async def signup(body:Credentials):
    payload={'email':body.email,'password':body.password}
    if body.name and body.name.strip(): payload['data']={'full_name':body.name.strip()[:160]}
    return await auth_request('signup',payload)
@router.post('/login')
async def login(body:Credentials):
    return await auth_request('token?grant_type=password',{'email':body.email,'password':body.password})
@router.post('/logout')
async def logout(authorization: str | None = Header(default=None)):
    if not authorization or not authorization.lower().startswith('bearer '): raise HTTPException(401,'Bearer token required')
    if not settings.supabase_url or not settings.supabase_anon_key: raise HTTPException(503,'Supabase Auth is not configured')
    async with httpx.AsyncClient(timeout=15) as client:
        response=await client.post(f'{settings.supabase_url.rstrip("/")}/auth/v1/logout',headers={'apikey':settings.supabase_anon_key,'Authorization':authorization})
    if response.status_code>=400: raise HTTPException(response.status_code,'Supabase sign-out failed')
    return {'message':'Supabase session signed out'}
@router.post('/password-recovery')
async def password_recovery(body:EmailPayload): return await auth_request('recover',{'email':body.email})


@router.post('/resend-verification')
async def resend_verification(body: EmailPayload | None = None, authorization: str | None = Header(default=None)):
    """Resend signup confirmation, accepting an email or deriving it from the bearer session."""
    email = body.email if body else None
    if not email and authorization and authorization.lower().startswith('bearer '):
        if not settings.supabase_url or not settings.supabase_anon_key:
            raise HTTPException(503, 'Supabase Auth is not configured')
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.get(
                f'{settings.supabase_url.rstrip("/")}/auth/v1/user',
                headers={'apikey': settings.supabase_anon_key, 'Authorization': authorization},
            )
        if response.status_code >= 400:
            raise HTTPException(response.status_code, 'Could not identify the signed-in user')
        email = response.json().get('email')
    if not email:
        raise HTTPException(400, 'Email is required to resend confirmation')
    return await auth_request('resend', {'type': 'signup', 'email': email})
