"""Context-local routing for legacy NAIRA plugins running on clone clients."""
from contextvars import ContextVar
from contextlib import contextmanager

_ACTIVE_CLONE = ContextVar("naira_active_clone", default=None)
# One shared voice chat can have only one active stream owner at a time.
_ACTIVE_PLAYBACK_CLONES = {}


def current_clone():
    """Return (clone_client, clone_owner_id) for the current handler, if any."""
    return _ACTIVE_CLONE.get()


@contextmanager
def clone_context(client, owner_id):
    """Temporarily route global primary-app references to one clone client."""
    token = _ACTIVE_CLONE.set((client, int(owner_id)))
    try:
        yield
    finally:
        _ACTIVE_CLONE.reset(token)


def set_active_clone(chat_id, client, owner_id):
    """Associate a voice chat's active stream with the clone that started it."""
    _ACTIVE_PLAYBACK_CLONES[int(chat_id)] = (client, int(owner_id))


def get_active_clone(chat_id):
    """Return the clone context responsible for the active stream in a chat."""
    return _ACTIVE_PLAYBACK_CLONES.get(int(chat_id))


def clear_active_clone(chat_id, client=None):
    """Clear active ownership, optionally only when called by its owning clone."""
    chat_id = int(chat_id)
    active = _ACTIVE_PLAYBACK_CLONES.get(chat_id)
    if active is not None and (client is None or active[0] is client):
        _ACTIVE_PLAYBACK_CLONES.pop(chat_id, None)


def active_chats_for(client):
    """Return voice chats currently owned by a particular clone client."""
    return [
        chat_id
        for chat_id, (owner, _owner_id) in list(_ACTIVE_PLAYBACK_CLONES.items())
        if owner is client
    ]
