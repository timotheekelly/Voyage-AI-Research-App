from bson import ObjectId
from bson.errors import InvalidId

from app.errors import ApiException


def parse_object_id(value: str, what: str) -> ObjectId:
    """Parse an id from the API boundary. A malformed id cannot exist, so it is reported as not found."""
    try:
        return ObjectId(value)
    except (InvalidId, TypeError) as exc:
        raise ApiException.not_found(what) from exc
