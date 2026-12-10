import os
os.environ['DATABASE_URL']='sqlite://'
os.environ['SUPABASE_JWT_SECRET']='test-secret-test-secret-test-secret-1234567890'
os.environ['SUPABASE_JWT_ISSUER']='https://test.supabase.co/auth/v1'
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.database.base import Base
from app.database.session import get_db
from app.auth.dependencies import get_current_user
from app.main import app
from app.models.entities import User

@pytest.fixture
def client():
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    TestingSession=sessionmaker(bind=engine,autoflush=False,expire_on_commit=False)
    Base.metadata.create_all(engine)
    db=TestingSession(); user=User(auth_user_id='test-auth-id',email='test@example.com'); db.add(user); db.commit(); db.refresh(user)
    def override_db():
        try: yield db
        finally: pass
    app.dependency_overrides[get_db]=override_db
    app.dependency_overrides[get_current_user]=lambda:user
    yield TestClient(app)
    app.dependency_overrides.clear(); db.close(); Base.metadata.drop_all(engine)
