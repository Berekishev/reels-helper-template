"""Publishes a reel straight from disk through Instagram's resumable upload."""
import time
from pathlib import Path

import requests

GRAPH = "https://graph.facebook.com"
UPLOAD = "https://rupload.facebook.com/ig-api-upload"


def _check(response: requests.Response, step: str) -> dict:
    if not response.ok:
        raise RuntimeError(f"Instagram {step} {response.status_code}: {response.text[:500]}")
    return response.json()


def publish_reel(user_id: str, token: str, video: Path, caption: str, ai_label: bool,
                 wait_seconds: int = 600) -> str:
    auth = {"Authorization": f"Bearer {token}"}
    container = _check(requests.post(f"{GRAPH}/{user_id}/media", headers=auth, timeout=60, data={
        "media_type": "REELS", "upload_type": "resumable", "caption": caption[:2200],
        "share_to_feed": "true", "is_ai_generated": "true" if ai_label else "false",
    }), "container")["id"]
    with video.open("rb") as body:
        _check(requests.post(f"{UPLOAD}/{container}", data=body, timeout=600, headers={
            "Authorization": f"OAuth {token}", "offset": "0",
            "file_size": str(video.stat().st_size)}), "upload")
    deadline = time.monotonic() + wait_seconds
    while True:
        status = _check(requests.get(f"{GRAPH}/{container}", headers=auth, timeout=60,
                                     params={"fields": "status_code,status"}), "status")
        if status["status_code"] == "FINISHED":
            break
        if status["status_code"] in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram could not process the reel: {status.get('status')}")
        if time.monotonic() > deadline:
            raise RuntimeError("Instagram is still processing the reel after 10 minutes")
        time.sleep(10)
    return _check(requests.post(f"{GRAPH}/{user_id}/media_publish", headers=auth, timeout=60,
                                data={"creation_id": container}), "publish")["id"]
