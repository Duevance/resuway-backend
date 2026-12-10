from app.services.resume_intelligence import analyze_general_resume, analyze_job_match


def test_general_analysis_is_deterministic_and_explained():
    text = """Jane Doe\njane@example.com | +1 555 555 5555\nSUMMARY\nPython engineer\nEXPERIENCE\nSoftware Engineer 2022 - 2024\n- Built Python APIs serving 10,000 users\nEDUCATION\nBSc Computer Science\nSKILLS\nPython, FastAPI, PostgreSQL\n"""
    first = analyze_general_resume(text)
    second = analyze_general_resume(text)
    assert first == second
    assert 0 <= first["score"] <= 100
    assert "experience" in first["matchedSections"]
    assert "not an ats-vendor score" in first["methodology"].lower()
    assert first["quantifiedSignals"] >= 1


def test_job_match_normalizes_tokens_and_excludes_common_words():
    result = analyze_job_match("Python FastAPI PostgreSQL APIs", "We need Python and FastAPI with AWS cloud experience")
    assert result["matchedKeywords"] == ["fastapi", "python"]
    assert "aws" in result["missingKeywords"]
    assert result["score"] == 50
    assert "not an ats-vendor score" in result["methodology"].lower()


def test_job_match_does_not_invent_resume_skills():
    result = analyze_job_match("Project coordination", "Python Kubernetes project coordination")
    assert "python" in result["missingKeywords"]
    assert "kubernetes" in result["missingKeywords"]
    assert result["score"] < 100


def test_upload_validation_rejects_extension_mismatch():
    from app.services.upload_validation import validate_resume_file, InvalidResumeFile
    import pytest
    with pytest.raises(InvalidResumeFile):
        validate_resume_file('resume.pdf', b'not a pdf')
    with pytest.raises(InvalidResumeFile):
        validate_resume_file('resume.docx', b'PK but not a zip archive')


def test_upload_validation_accepts_generated_docx():
    from app.services.upload_validation import validate_resume_file
    from io import BytesIO
    from docx import Document
    stream = BytesIO()
    Document().save(stream)
    validate_resume_file('resume.docx', stream.getvalue())
