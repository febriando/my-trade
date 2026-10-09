from fastapi import Security, HTTPException, status
from fastapi.security.api_key import APIKeyHeader, APIKeyQuery
from app.core.config import settings

api_key_header = APIKeyHeader(name="X-Bridge-Key", auto_error=False)
api_key_query = APIKeyQuery(name="api_key", auto_error=False)


async def verify_bridge_api_key(
    header_key: str | None = Security(api_key_header),
    query_key: str | None = Security(api_key_query)
) -> str:
    key = header_key or query_key
    if not key or key != settings.BRIDGE_API_KEY:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing Bridge API Key"
        )
    return key
