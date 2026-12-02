"""Save ebook files in a private Supabase Storage bucket.

Render's free plan wipes its own disk on every deploy, so files must live elsewhere.
Settings come from .env: SUPABASE_URL, SUPABASE_SERVICE_KEY, SUPABASE_BUCKET.
"""
import urllib.error
import urllib.request

from django.conf import settings


class StorageError(Exception):
    """The file could not be saved; the message is safe to show to an admin."""


def upload(path, data, content_type):
    """Upload bytes to <bucket>/<path>, replacing any file already there."""
    if not (settings.SUPABASE_URL and settings.SUPABASE_SERVICE_KEY):
        raise StorageError("File storage is not configured (SUPABASE_URL / SUPABASE_SERVICE_KEY).")

    url = f"{settings.SUPABASE_URL.rstrip('/')}/storage/v1/object/{settings.SUPABASE_BUCKET}/{path}"
    request = urllib.request.Request(url, data=data, method="POST", headers={
        "Authorization": f"Bearer {settings.SUPABASE_SERVICE_KEY}",
        "apikey": settings.SUPABASE_SERVICE_KEY,
        "Content-Type": content_type,
        "x-upsert": "true",  # editing an ebook replaces its old file
    })
    try:
        with urllib.request.urlopen(request, timeout=60):
            pass
    except (urllib.error.URLError, TimeoutError) as exc:
        raise StorageError("The file could not be uploaded to storage. Please try again.") from exc
