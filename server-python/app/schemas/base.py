from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


class RequestModel(BaseModel):
    """Incoming JSON uses camelCase. Unknown fields are rejected so a version never silently ignores a setting."""

    model_config = ConfigDict(alias_generator=to_camel, extra="forbid", str_strip_whitespace=True)


class ResponseModel(BaseModel):
    """Outgoing JSON uses camelCase aliases; fields are built by Python (snake_case) name."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)
