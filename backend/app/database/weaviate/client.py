import weaviate
from contextlib import asynccontextmanager
from typing import Any, AsyncGenerator
import logging

logger = logging.getLogger(__name__)


def get_client():
    """Create and return a new async Weaviate client instance."""
    return weaviate.use_async_with_local()


@asynccontextmanager
async def get_weaviate_client() -> AsyncGenerator[Any, None]:
    """Async context manager that provides a dedicated Weaviate client per scope."""
    client = get_client()
    try:
        await client.connect()
        yield client
    except Exception as e:
        logger.error(f"Weaviate client error: {str(e)}")
        raise
    finally:
        try:
            await client.close()
        except Exception as e:
            logger.warning(f"Error closing Weaviate client: {str(e)}")
