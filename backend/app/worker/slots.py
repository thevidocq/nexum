"""The places of a worker for the jobs of a queue: a number that can change while it works."""

import asyncio


class Slots:
    """With fewer places than jobs running, those go on and no other starts until there is a place again."""

    def __init__(self, limit: int) -> None:
        self.limit, self.taken = limit, 0
        self._changed = asyncio.Event()

    @property
    def free(self) -> int:
        return max(0, self.limit - self.taken)

    async def acquire(self) -> None:
        while self.taken >= self.limit:
            self._changed.clear()
            await self._changed.wait()
        self.taken += 1

    def release(self) -> None:
        self.taken -= 1
        self._changed.set()

    def resize(self, limit: int) -> None:
        self.limit = limit
        self._changed.set()
