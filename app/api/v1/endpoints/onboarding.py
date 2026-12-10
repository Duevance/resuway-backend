"""Authenticated onboarding progress and completion endpoints."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.database.session import get_db
from app.models.entities import CareerRecord, Profile, User

router = APIRouter(prefix="/onboarding", tags=["Onboarding"])


class OnboardingAnswers(BaseModel):
    model_config = ConfigDict(extra="ignore")
    goal: str = Field(default="", max_length=160)
    experienceLevel: Literal["", "student", "entry", "mid", "senior", "career-change"] = ""
    targetRole: str = Field(default="", max_length=255)
    industry: str = Field(default="", max_length=160)
    location: str = Field(default="", max_length=255)
    workMode: Literal["", "remote", "hybrid", "onsite", "any"] = ""
    skills: list[str] = Field(default_factory=list, max_length=100)
    seekingTimeline: str = Field(default="", max_length=120)


class SaveProgress(BaseModel):
    step: int = Field(ge=0, le=4)
    answers: OnboardingAnswers = Field(default_factory=OnboardingAnswers)


class CompleteOnboarding(BaseModel):
    answers: OnboardingAnswers = Field(default_factory=OnboardingAnswers)


def _answers(user: User) -> dict:
    saved = (user.settings or {}).get("onboarding", {})
    answers = saved.get("answers", {}) if isinstance(saved, dict) else {}
    return OnboardingAnswers.model_validate(answers).model_dump()


def _state(user: User) -> dict:
    saved = (user.settings or {}).get("onboarding", {})
    saved = saved if isinstance(saved, dict) else {}
    return {
        "step": max(0, min(int(saved.get("step", 0) or 0), 4)),
        "answers": _answers(user),
        "complete": bool(saved.get("complete", False)),
    }


def user_payload(user: User) -> dict:
    settings = user.settings or {}
    onboarding = settings.get("onboarding", {}) if isinstance(settings, dict) else {}
    name = (user.display_name or "").strip() or user.email.split("@", 1)[0]
    plan = settings.get("plan", "free")
    if plan not in {"free", "single", "plus"}:
        plan = "free"
    return {
        "id": str(user.id),
        "email": user.email,
        "name": name,
        "emailVerified": bool(user.email_verified),
        "onboardingComplete": bool((onboarding or {}).get("complete", False)),
        "plan": plan,
        "twoFactorEnabled": bool(settings.get("twoFactorEnabled", False)),
    }


@router.get("")
def get_onboarding(user: User = Depends(get_current_user)):
    return _state(user)


@router.put("")
def save_onboarding_progress(
    body: SaveProgress,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    settings = dict(user.settings or {})
    previous = settings.get("onboarding", {})
    previous = previous if isinstance(previous, dict) else {}
    # Do not allow a progress save to unset a previously completed onboarding.
    settings["onboarding"] = {
        "step": body.step,
        "answers": body.answers.model_dump(),
        "complete": bool(previous.get("complete", False)),
    }
    user.settings = settings
    db.commit()
    db.refresh(user)
    return _state(user)


@router.post("/complete")
def complete_onboarding(
    body: CompleteOnboarding,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    answers = body.answers.model_dump()
    profile = db.query(Profile).filter_by(user_id=user.id).first()
    if profile is None:
        profile = Profile(user_id=user.id, preferences={})
        db.add(profile)

    # Only populate fields supplied by onboarding; preserve existing profile data.
    if answers["location"].strip():
        profile.location = answers["location"].strip()
    preferences = dict(profile.preferences or {})
    preferences.update({
        "targetRole": answers["targetRole"].strip(),
        "industry": answers["industry"].strip(),
        "goal": answers["goal"],
        "experienceLevel": answers["experienceLevel"],
        "workMode": answers["workMode"],
        "seekingTimeline": answers["seekingTimeline"],
    })
    profile.preferences = preferences
    if answers["targetRole"].strip() and not profile.headline:
        profile.headline = answers["targetRole"].strip()

    # Skills entered during onboarding are user-provided claims, not verified credentials.
    existing = {
        (row.title or "").strip().casefold()
        for row in db.query(CareerRecord).filter_by(user_id=user.id, category="skills", status="active").all()
    }
    for skill in answers["skills"]:
        clean = str(skill).strip()[:255]
        if clean and clean.casefold() not in existing:
            db.add(CareerRecord(
                user_id=user.id, category="skills", title=clean, description=None,
                data={"source": "onboarding", "verificationStatus": "unverified"},
                source="user_provided", status="active",
            ))
            existing.add(clean.casefold())

    settings = dict(user.settings or {})
    settings["onboarding"] = {"step": 4, "answers": answers, "complete": True}
    user.settings = settings
    db.commit()
    db.refresh(user)
    return user_payload(user)
