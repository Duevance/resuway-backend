import re
from datetime import date, datetime
from uuid import UUID

def camel(name: str) -> str: return re.sub(r'_([a-z])',lambda m:m.group(1).upper(),name)
def snake(name: str) -> str: return re.sub(r'(?<!^)(?=[A-Z])','_',name).lower()
def serialize(obj):
    if isinstance(obj, list): return [serialize(x) for x in obj]
    if isinstance(obj, (UUID, date, datetime)): return str(obj)
    if hasattr(obj, '__table__'):
        return {camel(c.name): serialize(getattr(obj, c.name)) for c in obj.__table__.columns}
    if isinstance(obj, dict): return {camel(k) if '_' in k else k: serialize(v) for k,v in obj.items()}
    return obj
