"""Public task payload rules shared by API and Worker routes."""


ALLOWED_CAPABILITIES = frozenset(
    {"asr", "rewrite", "tts", "avatar", "lipsync", "render", "video_generation"}
)


def collect_asset_ids(value: object) -> set[int]:
    """Collect explicit asset references from a JSON-compatible payload."""
    found: set[int] = set()
    if isinstance(value, dict):
        for key, item in value.items():
            if (key == "asset_id" or key.endswith("_asset_id")) and type(item) is int:
                found.add(item)
            else:
                found.update(collect_asset_ids(item))
    elif isinstance(value, list):
        for item in value:
            found.update(collect_asset_ids(item))
    return found


def reject_remote_urls(value: object) -> None:
    """Reject public task inputs that could make a Worker fetch an arbitrary URL."""
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "url" or key.endswith("_url"):
                raise ValueError("task payload must use owned asset IDs, not URLs")
            reject_remote_urls(item)
    elif isinstance(value, list):
        for item in value:
            reject_remote_urls(item)
