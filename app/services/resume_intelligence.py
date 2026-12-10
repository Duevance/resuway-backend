"""Deterministic resume and job-description analysis.

This implementation is original Resuway code. Scores describe transparent
heuristics only; they are not predictions of ATS vendor ranking or hiring.
"""
from __future__ import annotations
import re
from collections import Counter
from typing import Any

_WORD = re.compile(r"[a-z][a-z0-9+#.\-/]{1,}", re.I)
_STOP = {
    "the", "and", "for", "with", "you", "are", "our", "will", "this", "that", "from",
    "have", "your", "their", "they", "about", "into", "who", "what", "job", "role",
    "work", "working", "team", "teams", "ability", "including", "using", "use", "years",
    "year", "required", "preferred", "responsibilities", "responsibility", "requirements",
    "requirement", "candidate", "candidate", "strong", "excellent", "good", "knowledge", "we", "need", "experience",
}
_STANDARD = {
    "experience": ("experience", "work experience", "employment", "professional experience"),
    "education": ("education", "academic background", "qualifications"),
    "skills": ("skills", "technical skills", "core competencies", "key skills"),
    "projects": ("projects", "selected projects", "personal projects"),
    "summary": ("summary", "professional summary", "profile", "objective"),
    "certifications": ("certifications", "certificates", "licenses"),
}

def _tokens(value: str) -> list[str]:
    return [x.lower().strip(".-/") for x in _WORD.findall(value or "") if x.lower() not in _STOP]

def _unique_terms(value: str) -> list[str]:
    return sorted(set(_tokens(value)))

def analyze_general_resume(text: str) -> dict[str, Any]:
    clean = (text or "").strip()
    lines = [x.strip() for x in clean.splitlines() if x.strip()]
    low = clean.lower()
    words = _tokens(clean)
    email = bool(re.search(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", clean, re.I))
    phone = bool(re.search(r"(?:\+?\d[\d ()-]{7,}\d)", clean))
    sections = [key for key, aliases in _STANDARD.items() if any(a in low for a in aliases)]
    bullet_lines = [x for x in lines if re.match(r"^(?:[•●▪*-]|\d+[.)])\s+", x)]
    quantified = len(re.findall(r"\b\d+(?:\.\d+)?\s*(?:%|x|k|m|million|billion|users?|customers?|clients?|projects?|years?|months?)?\b", clean, re.I))
    dates = len(re.findall(r"\b(?:19|20)\d{2}\b|\b(?:0?[1-9]|1[0-2])[/.-](?:19|20)?\d{2}\b", clean))
    repeated = [w for w, n in Counter(words).items() if n >= 8 and len(w) > 3]

    def bounded(value: float) -> int: return max(0, min(100, round(value)))
    checks = {
        "section_structure": (bounded(25 + min(5, len(sections)) * 15), f"Detected {len(sections)} conventional section types."),
        "contact_details": (bounded((55 if email else 0) + (30 if phone else 0) + (15 if re.search(r"\b[A-Z][a-z]+\s+[A-Z][a-z]+\b", clean) else 0)), "Email, phone and name-like contact signals; verify them manually."),
        "content_depth": (bounded(len(words) / 3.2), f"Analysed {len(words)} meaningful words; length alone does not establish quality."),
        "experience_evidence": (bounded(35 + min(4, len(bullet_lines)) * 12 + (12 if quantified else 0) + (8 if dates else 0)), f"Detected {len(bullet_lines)} bullet lines, {quantified} numeric signals and {dates} date signals."),
        "readability": (bounded(100 - min(50, max(0, len(re.findall(r"[^.!?\n]{220,}", clean))) * 12) - min(30, len(repeated) * 10)), "Heuristic line length and repeated-term check."),
    }
    weights = {"section_structure": .25, "contact_details": .15, "content_depth": .15, "experience_evidence": .30, "readability": .15}
    score = round(sum(checks[k][0] * weights[k] for k in checks))
    guidance = {
        "section_structure": "Use clear, conventional headings for relevant sections; do not add sections that do not apply.",
        "contact_details": "Check that your name, professional email and phone number are present and accurate.",
        "content_depth": "Add concise, factual evidence of responsibilities, tools and outcomes. Do not add unsupported claims.",
        "experience_evidence": "Use clear role dates and specific accomplishment bullets. Include metrics only when you can substantiate them.",
        "readability": "Prefer concise bullets, consistent tense and varied action verbs; remove repetition without changing meaning.",
    }
    categories = [{"name": k, "score": v[0], "explanation": v[1]} for k, v in checks.items()]
    issues = [{"priority": "high" if checks[k][0] < 45 else "medium", "category": k, "reason": checks[k][1], "recommendation": guidance[k]} for k in checks if checks[k][0] < 75]
    return {
        "mode": "general", "score": score,
        "methodology": "Original deterministic Resuway heuristic: weighted structure (25%), contact (15%), content depth (15%), experience evidence (30%) and readability (15%). Not an ATS-vendor score or hiring prediction.",
        "categories": categories,
        "strengths": [v[1] for v in checks.values() if v[0] >= 80],
        "issues": issues, "recommendations": issues,
        "matchedSections": sections, "bulletCount": len(bullet_lines), "quantifiedSignals": quantified,
    }

def analyze_job_match(resume_text: str, job_description: str) -> dict[str, Any]:
    resume_terms = set(_tokens(resume_text))
    jd_terms = _unique_terms(job_description)
    matched = [term for term in jd_terms if term in resume_terms]
    missing = [term for term in jd_terms if term not in resume_terms]
    score = round(100 * len(matched) / max(1, len(jd_terms)))
    # A term-level score is intentionally explicit and explainable. It does not infer skills.
    return {
        "mode": "job_match", "score": score,
        "matchedKeywords": matched, "missingKeywords": missing,
        "methodology": f"Exact normalized meaningful-token overlap: {len(matched)} of {len(jd_terms)} unique job-description terms found in resume text. This is a keyword signal, not an ATS-vendor score or hiring prediction.",
        "recommendations": [{"priority": "medium", "keyword": term, "recommendation": f"If '{term}' accurately describes your experience, add specific evidence in the relevant resume section. Do not add it otherwise."} for term in missing[:30]],
        "termCounts": {"jobDescriptionTerms": len(jd_terms), "matched": len(matched), "missing": len(missing)},
    }
