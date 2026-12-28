"""Lets only the dashboard's own page change something.

The server has no login, so any website open in the same browser could send it a
request. A browser always names the sending page in the Origin header.
"""

from fastapi import HTTPException, Request

JSON_MEDIA_TYPE = "application/json"


def require_own_page(request: Request) -> None:
    """The Host header is checked for every request, in response_security.py."""
    own_origin = f"{request.url.scheme}://{request.headers.get('host')}"
    if request.headers.get("origin") != own_origin:
        raise HTTPException(403, "Only the dashboard's own page can change the queue")
    # A page elsewhere can send a form without asking first, but it cannot send JSON.
    media_type = request.headers.get("content-type", "").partition(";")[0].strip()
    if media_type.lower() != JSON_MEDIA_TYPE:
        raise HTTPException(415, "Send JSON")
