import logging
from fastapi import FastAPI, Request, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from app.api.v1.endpoints import resources, core, auth, onboarding
from app.api.v1.endpoints import billing, admin, ai, resume_studio, workflows
from app.core.middleware import RequestContextMiddleware, RateLimitMiddleware

logging.basicConfig(level=getattr(logging,settings.log_level.upper(),logging.INFO))
app=FastAPI(title=settings.app_name,version='1.0.0',description='Career development SaaS backend — Part 1 API',openapi_url='/openapi.json',docs_url='/docs',redoc_url='/redoc')
app.add_middleware(RequestContextMiddleware)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(CORSMiddleware,allow_origins=settings.cors_origins,allow_credentials=True,allow_methods=['GET','POST','PUT','PATCH','DELETE','OPTIONS'],allow_headers=['Authorization','Content-Type','Accept'])
@app.exception_handler(Exception)
async def unexpected_error(request:Request,exc:Exception):
    logging.exception('Unhandled API exception')
    return JSONResponse(status_code=500,content={'message':'An unexpected server error occurred','fieldErrors':{}})
@app.exception_handler(HTTPException)
async def http_error(request:Request,exc:HTTPException):
    detail=exc.detail
    message=detail if isinstance(detail,str) else detail.get('message','Request failed') if isinstance(detail,dict) else 'Request failed'
    fields=detail.get('fieldErrors',{}) if isinstance(detail,dict) else {}
    return JSONResponse(status_code=exc.status_code,content={'message':message,'fieldErrors':fields},headers=exc.headers)
@app.exception_handler(RequestValidationError)
async def validation_error(request:Request,exc:RequestValidationError):
    fields={'.'.join(str(x) for x in e['loc']):e['msg'] for e in exc.errors()}
    return JSONResponse(status_code=422,content={'message':'Request validation failed','fieldErrors':fields})
@app.get('/health',tags=['Health'])
def health(): return {'status':'ok','environment':settings.app_env}
@app.get('/live',tags=['Health'])
def live(): return {'status':'alive'}
@app.get('/ready',tags=['Health'])
def ready():
    from app.database.session import engine
    from sqlalchemy import text
    try:
        with engine.connect() as conn: conn.execute(text('SELECT 1'))
        return {'status':'ready','database':'ok'}
    except Exception:
        raise HTTPException(503,'Database is not ready')
app.include_router(auth.router,prefix=settings.api_prefix)
app.include_router(onboarding.router,prefix=settings.api_prefix)
app.include_router(resume_studio.router,prefix=settings.api_prefix)
app.include_router(core.router,prefix=settings.api_prefix)
app.include_router(resources.router,prefix=settings.api_prefix)
app.include_router(billing.router,prefix=settings.api_prefix)
app.include_router(admin.router,prefix=settings.api_prefix)
app.include_router(ai.router,prefix=settings.api_prefix)
app.include_router(workflows.router,prefix=settings.api_prefix)
@app.on_event("startup")
async def validate_production_configuration():
    if settings.app_env.lower()=="production":
        missing=[]
        if not settings.database_url.startswith(("postgresql://","postgresql+psycopg://")): missing.append("DATABASE_URL must target PostgreSQL")
        if not settings.supabase_url: missing.append("SUPABASE_URL")
        if not settings.supabase_anon_key: missing.append("SUPABASE_ANON_KEY")
        if not settings.supabase_jwks_url and not settings.supabase_jwt_secret: missing.append("SUPABASE_JWKS_URL or SUPABASE_JWT_SECRET")
        if not settings.frontend_origins.strip(): missing.append("FRONTEND_ORIGINS")
        if missing: raise RuntimeError("Missing/invalid production configuration: "+", ".join(missing))

