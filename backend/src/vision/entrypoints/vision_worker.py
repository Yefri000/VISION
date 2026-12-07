import asyncio
import logging

import vision.db.models  # noqa: F401  (registra todas las tablas; sin esto las FK a users fallan)
from vision.vision_engine.worker import VisionService


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    asyncio.run(VisionService().run())


if __name__ == "__main__":
    main()
