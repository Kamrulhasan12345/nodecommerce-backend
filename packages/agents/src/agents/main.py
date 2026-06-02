"""Agents package entrypoint."""

import asyncio

import structlog

logger = structlog.get_logger(__name__)


async def _run() -> None:
    logger.info("agents.run.start")


def main() -> None:
    asyncio.run(_run())


if __name__ == "__main__":
    main()
