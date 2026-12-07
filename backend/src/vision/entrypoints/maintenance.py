import asyncio
import logging

import vision.db.models  # noqa: F401  (registra todas las tablas)
from vision.maintenance.runner import run_forever


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    asyncio.run(run_forever())


if __name__ == "__main__":
    main()
