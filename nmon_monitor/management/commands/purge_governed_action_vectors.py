"""Purge orphaned governed-action vectors from the knowledge base collection.

The governed-action catalog was migrated from Qdrant into markdown skills, so any
points still tagged ``category="governed_action"`` are stale and must be removed so
``search_knowledge`` never resurfaces them.
"""
from django.core.management.base import BaseCommand

from vector_db_service import KNOWLEDGE_COLLECTION, NmonVectorDB


class Command(BaseCommand):
    help = "Delete stale category='governed_action' vectors from the knowledge base."

    def handle(self, *args, **options):
        try:
            store = NmonVectorDB().store
        except Exception as error:
            self.stderr.write(f"Vector store unavailable: {error}")
            return
        try:
            removed = store.delete_where(
                KNOWLEDGE_COLLECTION, {"category": "governed_action"}
            )
        except Exception as error:
            self.stderr.write(f"Purge failed: {error}")
            return
        self.stdout.write(f"Removed {removed} governed_action vector(s).")
