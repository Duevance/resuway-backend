"""Content-based validation for uploaded resume documents."""
from __future__ import annotations
from io import BytesIO
from zipfile import BadZipFile, ZipFile

class InvalidResumeFile(ValueError):
    pass

def validate_resume_file(filename: str, content: bytes) -> None:
    ext = (filename.rsplit('.', 1)[-1] if '.' in filename else '').lower()
    if ext == 'pdf':
        if b'%PDF-' not in content[:1024]:
            raise InvalidResumeFile('The file extension does not match a valid PDF document.')
        return
    if ext == 'docx':
        try:
            with ZipFile(BytesIO(content)) as archive:
                names = archive.namelist()
                if 'word/document.xml' not in names or len(names) > 3000:
                    raise InvalidResumeFile('The DOCX document structure is invalid.')
                total = sum(item.file_size for item in archive.infolist())
                compressed = max(1, sum(item.compress_size for item in archive.infolist()))
                if total > 50 * 1024 * 1024 or total / compressed > 200:
                    raise InvalidResumeFile('The DOCX document exceeds safe processing limits.')
                if archive.testzip() is not None:
                    raise InvalidResumeFile('The DOCX archive is damaged.')
        except BadZipFile as exc:
            raise InvalidResumeFile('The file extension does not match a valid DOCX document.') from exc
        return
    if ext in {'png', 'jpg', 'jpeg', 'tif', 'tiff', 'bmp'}:
        try:
            from PIL import Image
            Image.MAX_IMAGE_PIXELS = 30_000_000
            with Image.open(BytesIO(content)) as image:
                if image.width * image.height > 30_000_000:
                    raise InvalidResumeFile('Image dimensions exceed the safety limit.')
                image.verify()
        except InvalidResumeFile:
            raise
        except Exception as exc:
            raise InvalidResumeFile('The file extension does not match a supported image.') from exc
        return
    raise InvalidResumeFile('Unsupported resume file type.')
