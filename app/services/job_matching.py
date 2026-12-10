import re

def tokens(text: str) -> set[str]: return {x for x in re.findall(r'[a-zA-Z][a-zA-Z+#.]{1,}', text.lower()) if x not in {'with','from','that','this','will','have','your','and','the','for','are','you','our','job','role','work'} }
def analyze_job(job_description: str, career_text: str, required_skills: list[str] | None=None):
    required = {s.strip().lower() for s in (required_skills or []) if s.strip()}
    if not required: required = tokens(job_description)
    profile = tokens(career_text); matched = sorted(required & profile); missing = sorted(required - profile)
    score = round(100 * len(matched) / max(1,len(required)), 1)
    return {'score':score,'breakdown':{'requiredCount':len(required),'matchedCount':len(matched),'missingCount':len(missing),'matchedSkills':matched,'missingSkills':missing},'recommendations':[f'Build evidence for {x}.' for x in missing[:10]],'disclaimer':'This explainable keyword overlap score is not a prediction of hiring success.'}
