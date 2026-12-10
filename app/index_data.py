from __future__ import annotations

import asyncio

from app.services import build_services


async def main() -> None:
    services = build_services()
    await services.index.ensure_index()
    print(f"Indexed {services.index.source_count()} current documents.")


if __name__ == "__main__":
    asyncio.run(main())
