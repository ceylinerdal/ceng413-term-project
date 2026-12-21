"""Security headers added to every response.

The pages load only their own CSS and JavaScript files: there is no inline
script, no inline style and no file from another site. So the Content Security
Policy can forbid all of those. If someone managed to inject HTML into a page,
the browser would still refuse to run a script from it.
"""

from fastapi import Request

# Content Security Policy: what the browser may load, and from where.
CSP = "; ".join(
    [
        "default-src 'self'",       # anything not listed below: this site only
        "script-src 'self'",        # no inline scripts, no scripts from other sites
        "style-src 'self'",         # no inline styles
        "img-src 'self' data:",
        "connect-src 'self'",       # the board script polls this site only
        "object-src 'none'",        # no plugins
        "base-uri 'none'",
        "form-action 'self'",       # forms post to this site only
        "frame-ancestors 'none'",   # no other site may show these pages in a frame
    ]
)

HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",   # do not guess file types
    "X-Frame-Options": "DENY",             # older browsers: no framing (clickjacking)
    "Referrer-Policy": "same-origin",      # do not send page addresses to other sites
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


async def add_security_headers(request: Request, call_next):
    """Middleware: let the route build the response, then add the headers."""
    response = await call_next(request)
    for name, value in HEADERS.items():
        response.headers.setdefault(name, value)
    return response
