import jwt
from jwt import PyJWKClient
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from app.core.config import settings
from app.database.session import get_db
from app.models.entities import User

bearer = HTTPBearer(auto_error=False)
_jwks = None

def verify_supabase_token(token: str) -> dict:
    try:
        if settings.supabase_jwks_url:
            global _jwks
            if _jwks is None: _jwks = PyJWKClient(settings.supabase_jwks_url)
            key = _jwks.get_signing_key_from_jwt(token).key
            algorithms = ['ES256', 'RS256']
        elif settings.supabase_jwt_secret:
            key = settings.supabase_jwt_secret
            algorithms = ['HS256']
        else:
            raise HTTPException(status_code=503, detail='Supabase JWT verification is not configured')
        options = {'require': ['exp', 'sub', 'iss', 'aud']}
        kwargs = {'algorithms': algorithms, 'options': options, 'audience': settings.supabase_jwt_audience}
        if settings.supabase_jwt_issuer: kwargs['issuer'] = settings.supabase_jwt_issuer
        claims = jwt.decode(token, key, **kwargs)
        if not claims.get('sub'): raise jwt.InvalidTokenError('Missing subject')
        return claims
    except HTTPException: raise
    except Exception as exc: raise HTTPException(status_code=401, detail='Invalid or expired authentication token') from exc

def get_current_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)) -> User:
    if credentials is None: raise HTTPException(status_code=401, detail='Authentication required', headers={'WWW-Authenticate':'Bearer'})
    claims = verify_supabase_token(credentials.credentials)
    auth_id = claims['sub']
    user = db.query(User).filter(User.auth_user_id == auth_id, User.deleted_at.is_(None)).first()
    if not user:
        email = claims.get('email') or f'{auth_id}@unknown.invalid'
        user = User(auth_user_id=auth_id, email=email, email_verified=bool(claims.get('email_verified')), display_name=claims.get('user_metadata', {}).get('full_name'))
        db.add(user); db.commit(); db.refresh(user)
    if user.status != 'active': raise HTTPException(status_code=403, detail='Account is not active')
    return user

def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != 'admin': raise HTTPException(status_code=403, detail='Administrator permission required')
    return user
