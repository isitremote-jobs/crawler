from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TRACKING_PARAM_PREFIXES = ("utm_",)
TRACKING_PARAMS = {
    "fbclid",
    "gclid",
    "gclsrc",
    "dclid",
    "msclkid",
    "mc_cid",
    "mc_eid",
    "igshid",
    "sessionid",
    "session_id",
    "ref",
    "ref_src",
    "source",
    "trk",
    "trkinfo",
    "si",
    "ncid",
    "ocid",
    "gh_src",
}


def canonicalize_url(url: str | None) -> str:
    if not url:
        return ""
    parts = urlsplit(url.strip())
    host = parts.hostname.lower() if parts.hostname else ""
    if parts.port:
        host = f"{host}:{parts.port}"
    scheme = (parts.scheme or "https").lower()
    kept = []
    for key, value in parse_qsl(parts.query, keep_blank_values=True):
        lowered = key.lower()
        if lowered in TRACKING_PARAMS:
            continue
        if any(lowered.startswith(prefix) for prefix in TRACKING_PARAM_PREFIXES):
            continue
        kept.append((key, value))
    query = urlencode(kept, doseq=True)
    path = parts.path.rstrip("/") or ""
    return urlunsplit((scheme, host, path, query, ""))
