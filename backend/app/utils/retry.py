import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import TypeVar

T = TypeVar("T")


async def retry_async(
    fn: Callable[[], Awaitable[T]],
    attempts: int = 3,
    base_delay_sec: float = 0.5,
    retry_exceptions: tuple[type[BaseException], ...] = (Exception,),
) -> T:
    last_err: BaseException | None = None
    for attempt in range(attempts):
        try:
            return await fn()
        except retry_exceptions as exc:
            last_err = exc
            if attempt < attempts - 1:
                await asyncio.sleep(base_delay_sec * (2 ** attempt))
    assert last_err is not None
    raise last_err


def retry_sync(
    fn: Callable[[], T],
    attempts: int = 3,
    base_delay_sec: float = 0.5,
    retry_exceptions: tuple[type[BaseException], ...] = (Exception,),
) -> T:
    last_err: BaseException | None = None
    for attempt in range(attempts):
        try:
            return fn()
        except retry_exceptions as exc:
            last_err = exc
            if attempt < attempts - 1:
                time.sleep(base_delay_sec * (2 ** attempt))
    assert last_err is not None
    raise last_err
