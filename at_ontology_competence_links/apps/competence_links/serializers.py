import math
from collections.abc import Mapping

from adrf import fields
from adrf import serializers
from rest_framework.exceptions import ValidationError

from at_ontology.apps.ontology.models import Relationship
from at_ontology_competence_links.apps.competence_links import service


class AsyncUUIDField(fields.UUIDField):
    async def ato_internal_value(self, data):
        return self.to_internal_value(data)

    async def ato_representation(self, value):
        return self.to_representation(value)


class CompetenceLinkSerializer(serializers.ModelSerializer):
    id = AsyncUUIDField(read_only=True)
    element_id = AsyncUUIDField(read_only=True)
    competence_id = fields.CharField(max_length=64)
    weight = fields.FloatField(required=True, allow_null=False)

    class Meta:
        model = Relationship
        fields = ("id", "element_id", "competence_id", "weight")

    def validate_weight(self, value):
        raw = self.initial_data.get("weight") if isinstance(self.initial_data, Mapping) else value
        if (
            isinstance(raw, bool)
            or not isinstance(raw, (int, float))
            or not math.isfinite(float(raw))
        ):
            raise ValidationError("Вес связи должен быть конечным числом")
        return raw

    def _user_id(self):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if user is not None and getattr(user, "is_authenticated", False):
            return int(user.pk)
        return None

    async def ato_representation(self, instance):
        return await service.serialize_link_instance(instance)

    async def acreate(self, validated_data):
        payload = {
            "competence_id": validated_data["competence_id"],
            "weight": validated_data["weight"],
        }
        result = await service.create_link(
            str(self.context.get("ontology_id")),
            str(self.context.get("element_id")),
            payload,
            user_id=self._user_id(),
        )
        return await service.get_link_relationship(result["id"])

    async def aupdate(self, instance, validated_data):
        payload = {}
        if "weight" in validated_data:
            payload["weight"] = validated_data["weight"]
        result = await service.update_link(
            str(self.context.get("ontology_id")),
            str(self.context.get("element_id")),
            str(instance.pk),
            payload,
            user_id=self._user_id(),
        )
        return await service.get_link_relationship(result["id"])
