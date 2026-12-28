"""Context-local routing for legacy NAIRA plugins running on clone clients."""
from contextvars import ContextVar
from contextlib import contextmanager

_ACTIVE_CLONE = ContextVar("naira_active_clone", default=None)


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
