"""
Fetches live USD→INR exchange rate every 3-4 hours and upserts into the
exchange_rates collection. Run as a background task on server startup.
"""
import asyncio
import logging
from datetime import datetime

import httpx

logger = logging.getLogger(__name__)

RATE_API_URL = "https://open.er-api.com/v6/latest/USD"
INTERVAL_SECONDS = 3 * 60 * 60  # 3 hours


async def fetch_and_store():
    from database import exchange_rates
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(RATE_API_URL)
            data = resp.json()
        inr_rate = data["rates"].get("INR")
        if inr_rate:
            await exchange_rates.replace_one(
                {"_id": "USD_INR"},
                {
                    "_id": "USD_INR",
                    "rate": inr_rate,
                    "source": "open.er-api.com",
                    "updated_at": datetime.utcnow().isoformat(),
                },
                upsert=True,
            )
            logger.info(f"Exchange rate updated: 1 USD = {inr_rate} INR")
    except Exception as e:
        logger.error(f"Failed to fetch exchange rate: {e}")


async def run_cron():
    while True:
        await fetch_and_store()
        await asyncio.sleep(INTERVAL_SECONDS)
