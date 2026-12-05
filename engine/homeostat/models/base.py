from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict, model_serializer
from pydantic.alias_generators import to_camel


class Model(BaseModel):
    """Base for every wire model: camelCase JSON, optional fields left out when None.

    Fields typed `T | null` in TypeScript are listed in `keep_null` so they serialize as null.
    """

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        serialize_by_alias=True,
        validate_by_name=True,
        validate_by_alias=True,
    )
    keep_null: ClassVar[frozenset[str]] = frozenset()

    @model_serializer(mode="wrap")
    def _drop_none(self, handler: Any) -> Any:
        data = handler(self)
        if not isinstance(data, dict):
            return data
        for name, field in type(self).model_fields.items():
            if name in self.keep_null or field.is_required():
                continue
            if getattr(self, name, None) is None:
                data.pop(field.alias or name, None)
                data.pop(name, None)
        return data

    def wire(self) -> dict[str, Any]:
        return self.model_dump(mode="json", by_alias=True)
