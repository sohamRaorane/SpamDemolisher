async def fetch_quote(item_id: str) -> dict[str, object]:
    """Async shape is outside the Stage 3 supported callable contract."""
    return {"item_id": item_id}
