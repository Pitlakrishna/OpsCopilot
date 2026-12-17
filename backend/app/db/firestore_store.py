from typing import Any

from app.auth import _get_firebase_app
from app.config import Settings
from app.schemas.workspace import ConversationMessage, DocumentRecord


class FirestoreMirror:
    """Optional Firestore persistence for document metadata and chat threads."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._db: Any | None = None

    def _get_client(self):
        if not self._settings.use_firestore:
            return None
        if self._db is not None:
            return self._db
        app = _get_firebase_app(self._settings)
        if app is None:
            return None
        from firebase_admin import firestore

        self._db = firestore.client(app=app)
        return self._db

    def save_document(self, doc: DocumentRecord) -> bool:
        client = self._get_client()
        if client is None:
            return False
        client.collection("documents").document(doc.id).set(doc.model_dump())
        return True

    def save_message(self, conversation_id: str, title: str, msg: ConversationMessage) -> bool:
        client = self._get_client()
        if client is None:
            return False
        conv_ref = client.collection("conversations").document(conversation_id)
        conv_ref.set({"id": conversation_id, "title": title[:64]}, merge=True)
        conv_ref.collection("messages").document(msg.id).set(
            {
                "id": msg.id,
                "role": msg.role,
                "content": msg.content,
                "created_at": msg.created_at,
                "used_tools": msg.used_tools,
                "citations": [c.model_dump() for c in msg.citations],
            }
        )
        return True
