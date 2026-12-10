import uuid
from datetime import datetime, timezone
from sqlalchemy import String, Text, Boolean, DateTime, ForeignKey, Integer, Float, UniqueConstraint, Index, CHAR
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.types import JSON, TypeDecorator
from sqlalchemy.orm import Mapped, mapped_column
from app.database.base import Base

JSONType = JSON().with_variant(JSONB, 'postgresql')
class GUID(TypeDecorator):
    impl = CHAR
    cache_ok = True
    def load_dialect_impl(self, dialect):
        return dialect.type_descriptor(UUID(as_uuid=True) if dialect.name == 'postgresql' else CHAR(36))
    def process_bind_param(self, value, dialect):
        if value is None: return None
        return value if dialect.name == 'postgresql' else str(value)
    def process_result_value(self, value, dialect):
        if value is None: return None
        return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))
def uid(): return uuid.uuid4()
def now(): return datetime.now(timezone.utc)
class TimestampMixin:
    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now, nullable=False)

class User(TimestampMixin, Base):
    __tablename__='users'
    auth_user_id: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    email: Mapped[str] = mapped_column(String(320), index=True)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    role: Mapped[str] = mapped_column(String(32), default='user')
    status: Mapped[str] = mapped_column(String(32), default='active')
    display_name: Mapped[str|None] = mapped_column(String(160))
    settings: Mapped[dict] = mapped_column(JSONType, default=dict)
    deleted_at: Mapped[datetime|None] = mapped_column(DateTime(timezone=True))

class OwnedEntity(TimestampMixin):
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    title: Mapped[str] = mapped_column(String(255), default='')
    description: Mapped[str|None] = mapped_column(Text)
    data: Mapped[dict] = mapped_column(JSONType, default=dict)

class Profile(TimestampMixin, Base):
    __tablename__='profiles'
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), unique=True, index=True)
    first_name: Mapped[str|None] = mapped_column(String(100)); last_name: Mapped[str|None] = mapped_column(String(100))
    headline: Mapped[str|None] = mapped_column(String(255)); summary: Mapped[str|None] = mapped_column(Text)
    location: Mapped[str|None] = mapped_column(String(255)); phone: Mapped[str|None] = mapped_column(String(40))
    preferences: Mapped[dict] = mapped_column(JSONType, default=dict)

class CareerRecord(OwnedEntity, Base):
    __tablename__='career_records'
    category: Mapped[str] = mapped_column(String(40), index=True)
    source: Mapped[str] = mapped_column(String(40), default='user_provided')
    status: Mapped[str] = mapped_column(String(40), default='active')
    start_date: Mapped[str|None] = mapped_column(String(20)); end_date: Mapped[str|None] = mapped_column(String(20))
    organization: Mapped[str|None] = mapped_column(String(255)); position: Mapped[str|None] = mapped_column(String(255))

class RecordVersion(TimestampMixin, Base):
    __tablename__='record_versions'
    record_type: Mapped[str] = mapped_column(String(60), index=True); record_id: Mapped[str] = mapped_column(String(36), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    snapshot: Mapped[dict] = mapped_column(JSONType)

class Resume(OwnedEntity, Base):
    __tablename__='resumes'
    name: Mapped[str] = mapped_column(String(160), default='My Resume'); template_key: Mapped[str] = mapped_column(String(80), default='classic')
    status: Mapped[str] = mapped_column(String(32), default='draft'); version: Mapped[int] = mapped_column(Integer, default=1)

class ResumeSection(TimestampMixin, Base):
    __tablename__='resume_sections'
    resume_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('resumes.id', ondelete='CASCADE'), index=True)
    section_type: Mapped[str] = mapped_column(String(60)); heading: Mapped[str] = mapped_column(String(160))
    sort_order: Mapped[int] = mapped_column(Integer, default=0); visible: Mapped[bool] = mapped_column(Boolean, default=True)
    content: Mapped[dict] = mapped_column(JSONType, default=dict)

class ResumeVersion(TimestampMixin, Base):
    __tablename__='resume_versions'
    resume_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('resumes.id', ondelete='CASCADE'), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    version: Mapped[int] = mapped_column(Integer); snapshot: Mapped[dict] = mapped_column(JSONType)


class ATSReport(TimestampMixin, Base):
    __tablename__='ats_reports'
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    resume_id: Mapped[uuid.UUID|None] = mapped_column(ForeignKey('resumes.id', ondelete='SET NULL'), index=True)
    mode: Mapped[str] = mapped_column(String(24), index=True)
    score: Mapped[float] = mapped_column(Float)
    report: Mapped[dict] = mapped_column(JSONType, default=dict)
    source_text: Mapped[str|None] = mapped_column(Text)
    job_description: Mapped[str|None] = mapped_column(Text)


class Claim(TimestampMixin, Base):
    __tablename__='claims'
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    resume_id: Mapped[uuid.UUID|None] = mapped_column(ForeignKey('resumes.id', ondelete='SET NULL'))
    text: Mapped[str] = mapped_column(Text); classification: Mapped[str] = mapped_column(String(40), default='requires_review')
    severity: Mapped[str] = mapped_column(String(20), default='medium'); status: Mapped[str] = mapped_column(String(30), default='open')
    explanation: Mapped[str|None] = mapped_column(Text); source_ref: Mapped[str|None] = mapped_column(String(255))

class Job(TimestampMixin, Base):
    __tablename__='jobs'
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    company: Mapped[str|None] = mapped_column(String(255)); title: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text); location: Mapped[str|None] = mapped_column(String(255))
    requirements: Mapped[dict] = mapped_column(JSONType, default=dict)

class JobAnalysis(TimestampMixin, Base):
    __tablename__='job_analyses'
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('jobs.id', ondelete='CASCADE'), index=True)
    score: Mapped[float] = mapped_column(Float); breakdown: Mapped[dict] = mapped_column(JSONType)
    recommendations: Mapped[list] = mapped_column(JSONType, default=list)

class Application(OwnedEntity, Base):
    __tablename__='applications'
    company: Mapped[str|None] = mapped_column(String(255)); job_title: Mapped[str] = mapped_column(String(255), default='')
    status: Mapped[str] = mapped_column(String(32), default='saved', index=True)
    job_id: Mapped[uuid.UUID|None] = mapped_column(ForeignKey('jobs.id', ondelete='SET NULL'))
    resume_id: Mapped[uuid.UUID|None] = mapped_column(ForeignKey('resumes.id', ondelete='SET NULL'))
    follow_up_at: Mapped[datetime|None] = mapped_column(DateTime(timezone=True))

class ApplicationEvent(TimestampMixin, Base):
    __tablename__='application_events'
    application_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('applications.id', ondelete='CASCADE'), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    event_type: Mapped[str] = mapped_column(String(60)); note: Mapped[str|None] = mapped_column(Text); payload: Mapped[dict] = mapped_column(JSONType, default=dict)

class CoverLetter(OwnedEntity, Base):
    __tablename__='cover_letters'
    application_id: Mapped[uuid.UUID|None] = mapped_column(ForeignKey('applications.id', ondelete='SET NULL'))
    job_id: Mapped[uuid.UUID|None] = mapped_column(ForeignKey('jobs.id', ondelete='SET NULL'))
    resume_id: Mapped[uuid.UUID|None] = mapped_column(ForeignKey('resumes.id', ondelete='SET NULL'))
    body: Mapped[str] = mapped_column(Text, default=''); version: Mapped[int] = mapped_column(Integer, default=1)

class InterviewSession(OwnedEntity, Base):
    __tablename__='interview_sessions'
    job_id: Mapped[uuid.UUID|None] = mapped_column(ForeignKey('jobs.id', ondelete='SET NULL'))
    status: Mapped[str] = mapped_column(String(32), default='draft'); session_type: Mapped[str] = mapped_column(String(40), default='text')

class InterviewQuestion(TimestampMixin, Base):
    __tablename__='interview_questions'
    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('interview_sessions.id', ondelete='CASCADE'), index=True)
    prompt: Mapped[str] = mapped_column(Text); category: Mapped[str] = mapped_column(String(40), default='behavioral')
    answer: Mapped[str|None] = mapped_column(Text); feedback: Mapped[str|None] = mapped_column(Text)

class Roadmap(OwnedEntity, Base):
    __tablename__='roadmaps'
    target_role: Mapped[str|None] = mapped_column(String(255)); status: Mapped[str] = mapped_column(String(32), default='active')

class Milestone(TimestampMixin, Base):
    __tablename__='milestones'
    roadmap_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('roadmaps.id', ondelete='CASCADE'), index=True)
    title: Mapped[str] = mapped_column(String(255)); status: Mapped[str] = mapped_column(String(32), default='pending')
    due_date: Mapped[str|None] = mapped_column(String(20)); sort_order: Mapped[int] = mapped_column(Integer, default=0)

class LinkedInDraft(OwnedEntity, Base):
    __tablename__='linkedin_drafts'
    draft_type: Mapped[str] = mapped_column(String(40)); content: Mapped[str] = mapped_column(Text, default=''); version: Mapped[int] = mapped_column(Integer, default=1)

class Portfolio(OwnedEntity, Base):
    __tablename__='portfolios'
    slug: Mapped[str] = mapped_column(String(100), unique=True, index=True); is_public: Mapped[bool] = mapped_column(Boolean, default=False)
    seo_title: Mapped[str|None] = mapped_column(String(255)); seo_description: Mapped[str|None] = mapped_column(Text)

class PortfolioProject(TimestampMixin, Base):
    __tablename__='portfolio_projects'
    portfolio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('portfolios.id', ondelete='CASCADE'), index=True)
    title: Mapped[str] = mapped_column(String(255)); description: Mapped[str|None] = mapped_column(Text)
    technologies: Mapped[list] = mapped_column(JSONType, default=list); sort_order: Mapped[int] = mapped_column(Integer, default=0)

class StoredFile(TimestampMixin, Base):
    __tablename__='stored_files'
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    bucket: Mapped[str] = mapped_column(String(100)); path: Mapped[str] = mapped_column(String(500), unique=True)
    original_name: Mapped[str] = mapped_column(String(255)); content_type: Mapped[str] = mapped_column(String(120)); size_bytes: Mapped[int] = mapped_column(Integer)

class AuditEvent(TimestampMixin, Base):
    __tablename__='audit_events'
    user_id: Mapped[uuid.UUID|None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'), index=True)
    action: Mapped[str] = mapped_column(String(100)); resource_type: Mapped[str] = mapped_column(String(80)); resource_id: Mapped[str|None] = mapped_column(String(36)); details: Mapped[dict] = mapped_column(JSONType, default=dict)
