"""Prevent accidental ORM mutation of immutable accounting entries."""
from sqlalchemy import event
from sqlalchemy.orm import Session
from app.models.billing import LedgerEntry

@event.listens_for(Session, "before_flush")
def protect_ledger_entries(session, flush_context, instances):
    if any(isinstance(obj, LedgerEntry) for obj in session.deleted):
        raise ValueError("Ledger entries are immutable and cannot be deleted")
    for obj in session.dirty:
        if isinstance(obj, LedgerEntry) and session.is_modified(obj, include_collections=True):
            raise ValueError("Ledger entries are immutable and cannot be modified")
