# ==========================================================
# Copyright (c) 2026 ArtistBots
# All Rights Reserved.
# ==========================================================
from collections import defaultdict, deque
from typing import Union

from ._dataclass import Media, Track
from ArtistMusic.core.clone_context import current_clone

MediaItem = Union[Media, Track]


class Queue:
    def __init__(self):
        """Keep a separate in-memory queue for each bot identity and chat."""
        self.queues: dict[object, deque[MediaItem]] = defaultdict(deque)

    @staticmethod
    def _key(chat_id: int):
        """Namespace clone queues while preserving the primary bot's old keys."""
        context = current_clone()
        if context is None:
            return chat_id
        clone_client, _owner_id = context
        clone_id = getattr(clone_client, "id", None)
        return (int(clone_id), chat_id) if clone_id is not None else chat_id

    def add(self, chat_id: int, item: MediaItem) -> int:
        key = self._key(chat_id)
        self.queues[key].append(item)
        return len(self.queues[key]) - 1

    def check_item(self, chat_id: int, item_id: str) -> tuple[int, MediaItem | None]:
        queue = self.queues[self._key(chat_id)]
        return next(
            ((i, track) for i, track in enumerate(queue) if track.id == item_id),
            (-1, None),
        )

    def force_add(self, chat_id: int, item: MediaItem, remove: int | bool = False) -> None:
        key = self._key(chat_id)
        self.remove_current(chat_id)
        self.queues[key].appendleft(item)
        if remove:
            self.queues[key].rotate(-remove)
            self.queues[key].popleft()
            self.queues[key].rotate(remove)

    def get_current(self, chat_id: int) -> MediaItem | None:
        queue = self.queues[self._key(chat_id)]
        return queue[0] if queue else None

    def get_next(self, chat_id: int, check: bool = False) -> MediaItem | None:
        queue = self.queues[self._key(chat_id)]
        if not queue:
            return None
        if check:
            return queue[1] if len(queue) > 1 else None
        queue.popleft()
        return queue[0] if queue else None

    def get_queue(self, chat_id: int) -> list[MediaItem]:
        return list(self.queues[self._key(chat_id)])

    def get_all(self, chat_id: int) -> list[MediaItem]:
        return self.get_queue(chat_id)

    def remove_current(self, chat_id: int) -> None:
        queue = self.queues[self._key(chat_id)]
        if queue:
            queue.popleft()

    def clear(self, chat_id: int) -> None:
        self.queues[self._key(chat_id)].clear()

    def peek_next(self, chat_id: int, count: int = 2) -> list[MediaItem]:
        queue = self.queues[self._key(chat_id)]
        if len(queue) <= 1:
            return []
        return list(queue)[1:count + 1]

    @staticmethod
    def is_downloaded(item: MediaItem) -> bool:
        return bool(getattr(item, "file_path", None))
