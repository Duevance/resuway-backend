import re
from uuid import uuid4
from fastapi import HTTPException, UploadFile
from app.core.config import settings
from app.models.entities import StoredFile

async def store_upload(file: UploadFile, user, db):
    name = re.sub(r'[^A-Za-z0-9._-]+','_',file.filename or 'upload')
    ext='.'+name.rsplit('.',1)[-1].lower() if '.' in name else ''
    if ext not in settings.upload_extensions: raise HTTPException(415,'File type is not allowed')
    data=await file.read(settings.max_upload_bytes+1)
    if len(data)>settings.max_upload_bytes: raise HTTPException(413,'File exceeds upload size limit')
    if not settings.supabase_url or not settings.supabase_service_role_key: raise HTTPException(503,'Supabase Storage is not configured')
    path=f'{user.id}/{uuid4()}-{name}'
    from supabase import create_client
    from supabase import create_client
    client=create_client(settings.supabase_url,settings.supabase_service_role_key)
    client.storage.from_(settings.storage_bucket).upload(path,data,{'content-type':file.content_type or 'application/octet-stream','upsert':'false'})
    row=StoredFile(user_id=user.id,bucket=settings.storage_bucket,path=path,original_name=name,content_type=file.content_type or 'application/octet-stream',size_bytes=len(data))
    db.add(row); db.commit(); db.refresh(row); return row

def signed_url(row, user):
    if row.user_id != user.id: raise HTTPException(404,'File not found')
    from supabase import create_client
    from supabase import create_client
    client=create_client(settings.supabase_url,settings.supabase_service_role_key)
    return client.storage.from_(row.bucket).create_signed_url(row.path,300)
