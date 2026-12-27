"""
Authentication helpers for StorySpark.

All endpoint modules import ``get_current_user`` from here rather than from
``app.main`` to avoid a circular import (``main.py`` imports the routers,
which import this module for the dependency).

The Google ID token is verified with ``google.oauth2.id_token.verify_oauth2_token``.
Supports Bearer tokens (manual/API clients, Firebase Auth, gcloud).

Logging is done exclusively through Python's standard ``logging`` library.
The ``app-log`` logger is wired to Google Cloud Logging at start-up by
``app.logging_setup.setup_cloud_logging()`` (which attaches a handler to the
root logger), so every ``logging.getLogger("app-log")`` call here and in the
endpoint modules automatically flows to GCP — no direct use of the
cloud-logging client is needed.
"""

import os

import logging

from google.oauth2 import id_token
from google.auth.transport import requests
from fastapi import Depends, Request, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

print("*************************DEV_MODE=", os.environ.get("DEV_MODE"))

# Module-level logger — flows to GCP Cloud Logging via setup_cloud_logging().
logger = logging.getLogger("app-log")

# HTTP Bearer scheme — clients send a Google ID token as a Bearer token.
# FastAPI automatically adds a ``bearerAuth`` security scheme to the OpenAPI
# document for every endpoint that uses ``Depends(get_current_user)``,
# which makes Swagger UI show lock icons on protected routes and an
# "Authorize" button for pasting the token.
bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
) -> dict:
    """Validates Google ID token (Bearer) and returns user information."""

    # DEV_MODE: bypass auth with a fake user for local development
    if os.environ.get("DEV_MODE", "").lower() in ("1", "true", "yes"):
        fake_email = os.environ.get("DEV_USER_EMAIL", "dev@localhost")
        request.state.current_user_email = fake_email
        logger.info(f"DEV_MODE: authenticated as {fake_email}")
        return {"email": fake_email, "idinfo": {"email": fake_email, "sub": "dev-user"}}

    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = credentials.credentials

    try:
        idinfo = id_token.verify_oauth2_token(
            token,
            requests.Request(),
            clock_skew_in_seconds=10,
        )
    except ValueError as e:
        logger.warning(f"Token verification failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except Exception as e:
        logger.warning(f"Authentication error: {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_email = idinfo.get("email")
    if not user_email:
        logger.warning("Token verification failed: no email claim found")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Store on request.state so the middleware can log "who called what"
    request.state.current_user_email = user_email

    logger.info(f"Authenticated user: {user_email}")
    return {"email": user_email, "idinfo": idinfo}