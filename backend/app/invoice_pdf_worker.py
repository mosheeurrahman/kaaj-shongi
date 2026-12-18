import argparse
import asyncio
import logging

from sqlalchemy.exc import SQLAlchemyError

from app.database import AsyncSessionLocal, engine
from app.services.invoice_email_service import process_next_email
from app.services.invoice_pdf_service import process_next_pdf


logger = logging.getLogger(__name__)


async def run_worker(once: bool) -> None:
    try:
        while True:
            try:
                async with AsyncSessionLocal() as db:
                    rendered = await process_next_pdf(db)
                    emailed = await process_next_email(db)
            except SQLAlchemyError:
                if once:
                    raise
                logger.warning("Could not update the invoice queues. Retrying shortly.")
                rendered = False
                emailed = False
            if once:
                return
            if not rendered and not emailed:
                await asyncio.sleep(5)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate and email saved invoice PDFs.")
    parser.add_argument("--once", action="store_true", help="Process at most one PDF and one email, then exit.")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    try:
        asyncio.run(run_worker(args.once))
    except KeyboardInterrupt:
        pass
