import re
from app.models.entities import CareerRecord

NUMERIC = re.compile(r'\b\d+(?:\.\d+)?\s*(?:%|x|k|m|million|billion|years?|months?|users?|clients?|projects?)?\b', re.I)
LEADERSHIP = re.compile(r'\b(led|managed|headed|directed|owned|supervised|founded)\b', re.I)
EXPERIENCE = re.compile(r'\b(experience|experienced|expert|proficient|specialist)\b', re.I)
def validate_claims(text: str, profile_facts: list[str] | None = None):
    facts = [x.lower() for x in (profile_facts or [])]; findings=[]
    for sentence in re.split(r'(?<=[.!?])\s+', text.strip()):
        if not sentence: continue
        matched = bool(facts and any(f in sentence.lower() or sentence.lower() in f for f in facts))
        flags=[]
        if NUMERIC.search(sentence): flags.append(('numerical_claim','high','Numerical claim should be supported by a source or evidence.'))
        if LEADERSHIP.search(sentence): flags.append(('leadership_claim','medium','Leadership or ownership wording requires supporting context.'))
        if EXPERIENCE.search(sentence): flags.append(('experience_claim','medium','Experience or proficiency wording should be traceable to Career Memory.'))
        if not flags and not matched: flags.append(('unsupported_claim','low','No matching Career Memory evidence was supplied to this deterministic check.'))
        for kind,severity,explanation in flags:
            findings.append({'claim':sentence,'type':kind,'severity':severity,'classification':'user_provided' if matched else 'requires_review','explanation':explanation})
    return {'status':'review_required' if findings else 'clear','findings':findings,'disclaimer':'Deterministic checks identify review candidates; they do not independently verify claims.'}
