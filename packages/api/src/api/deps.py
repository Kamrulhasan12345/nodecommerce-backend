from fastapi import HTTPException, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

security = HTTPBearer()


def verify_token(credentials: HTTPAuthorizationCredentials = Security(security)):
    """
    Very simple API key check as specified in CLAUDE.md.
    In a real system, this would decode a JWT or check a database.
    For now, we just ensure a token is provided and matches a known valid key.
    We'll accept 'demand-dev-token' as a static dev key for now.
    """
    valid_keys = ["nodecommerce-dev-token"]

    if credentials.credentials not in valid_keys:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API Key",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return credentials.credentials
