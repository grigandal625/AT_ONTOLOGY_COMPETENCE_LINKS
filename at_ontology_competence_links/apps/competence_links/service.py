import math
import os
import uuid
from dataclasses import dataclass

from django.db import IntegrityError
from rest_framework.exceptions import NotAuthenticated
from rest_framework.exceptions import NotFound
from rest_framework.exceptions import ValidationError

from at_ontology.apps.ontology.models import Ontology
from at_ontology.apps.ontology.models import Relationship
from at_ontology.apps.ontology.models import RelationshipPropertyAssignment
from at_ontology.apps.ontology.models import Vertex
from at_ontology.apps.ontology_model.family import (
    find_relationship_type_in_family,
)
from at_ontology.apps.ontology_model.family import find_vertex_type_in_family
from at_ontology.apps.ontology_model.models import OntologyModel
from at_ontology.apps.ontology_model.models import RelationshipType
from at_ontology.apps.ontology_model.models import RelationshipTypePropertyDefinition
from at_ontology.apps.ontology_model.models import VertexType
from at_ontology_competencies.apps.competencies import service as competencies_service
from at_ontology_structure.apps.course_structure import service as structure_service
from at_ontology_structure.apps.course_structure.compatibility import find_course_model_for_ontology
from at_ontology_structure.apps.course_structure.compatibility import get_compatible_models
from at_ontology_structure.apps.course_structure.compatibility import get_effective_settings
from at_ontology_structure.apps.course_structure.enums import CourseElementType
from at_ontology_structure.apps.course_structure.enums import VERTEX_ROLE_SETTINGS_KEYS
from at_ontology_structure.apps.course_structure.exceptions import Conflict


def _default_model_names() -> list[str]:
    env_names = [
        name.strip()
        for name in os.getenv("AT_ONTOLOGY_COMPETENCE_LINKS_DEFAULT_MODELS", "").split(",")
        if name.strip()
    ]
    return env_names


async def list_models_data() -> list[dict]:
    return await structure_service.list_models_data()


async def list_ontologies_data(user_id: int | None, model_names: list[str] | None = None) -> dict:
    if not model_names:
        env_names = _default_model_names()
        if env_names:
            model_names = env_names
        else:
            compatible_models = await get_compatible_models()
            model_names = [ontology_model.name for ontology_model in compatible_models]
    return await structure_service.list_ontologies_data(user_id, model_names=model_names)


async def get_ontology_detail(ontology_id: str, user_id: int | None) -> dict:
    return await structure_service.get_ontology_detail(ontology_id, user_id)


async def get_course_structure(ontology_id: str, user_id: int | None) -> dict:
    return await structure_service.get_ontology_tree(ontology_id, user_id)


async def get_competence_structure(ontology_id: str, user_id: int | None) -> dict:
    return await competencies_service.get_competence_structure(ontology_id, user_id)


async def get_model_vertex_type_names(ontology_model_id) -> list[str]:
    return await structure_service.get_model_vertex_type_names(ontology_model_id)


async def get_model_relationship_type_names(ontology_model_id) -> list[str]:
    return await structure_service.get_model_relationship_type_names(ontology_model_id)


async def get_model_type_property_names(ontology_model_id, type_name: str) -> list[str]:
    return await structure_service.get_model_type_property_names(ontology_model_id, type_name)


@dataclass
class OntologyContext:
    ontology: Ontology
    ontology_model: OntologyModel
    settings: dict
    link_type: RelationshipType
    weight_definition: RelationshipTypePropertyDefinition


@dataclass
class ElementContext:
    ontology: Ontology
    ontology_model: OntologyModel
    settings: dict
    element: Vertex
    link_type: RelationshipType
    weight_definition: RelationshipTypePropertyDefinition


def _parse_uuid_field(value, field: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except (ValueError, AttributeError, TypeError) as exc:
        raise ValidationError({field: "Некорректный идентификатор"}) from exc


def _parse_uuid_or_not_found(value, message: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except (ValueError, AttributeError, TypeError) as exc:
        raise NotFound(message) from exc


async def _get_ontology_or_404(ontology_id) -> Ontology:
    looked_up_id = _parse_uuid_or_not_found(ontology_id, "Онтология не найдена")
    ontology = await Ontology.objects.filter(pk=looked_up_id).afirst()
    if ontology is None:
        raise NotFound("Онтология не найдена")
    return ontology


def _check_read_access(ontology: Ontology, user_id: int | None) -> None:
    if ontology.user_id is not None and ontology.user_id != user_id:
        raise NotFound("Онтология не найдена")


def _check_write_access(ontology: Ontology, user_id: int | None) -> None:
    if ontology.user_id is None:
        return
    if user_id is None:
        raise NotAuthenticated("Требуется авторизация")
    _check_read_access(ontology, user_id)


async def _get_course_model(ontology: Ontology) -> OntologyModel:
    ontology_model = await find_course_model_for_ontology(ontology)
    if ontology_model is None:
        raise Conflict("Для онтологии не найдена совместимая модель")
    return ontology_model


def _element_type_names(settings: dict) -> set[str]:
    return {
        settings[VERTEX_ROLE_SETTINGS_KEYS[type_code]]
        for type_code in CourseElementType
        if settings.get(VERTEX_ROLE_SETTINGS_KEYS[type_code])
    }


async def _resolve_element_type_ids(
    ontology_model: OntologyModel, settings: dict
) -> set:
    type_ids = set()
    for type_name in _element_type_names(settings):
        vertex_type = await find_vertex_type_in_family(
            ontology_model.id, type_name
        )
        if vertex_type is not None:
            type_ids.add(vertex_type.id)
    return type_ids


async def _find_relationship_property_definition(relationship_type: RelationshipType, field_name: str):
    visited = set()
    current = relationship_type
    while current is not None and current.pk not in visited:
        visited.add(current.pk)
        definition = await RelationshipTypePropertyDefinition.objects.filter(
            relationship_type_id=current.pk, name=field_name
        ).afirst()
        if definition is not None:
            return definition
        if current.derived_from_id is None:
            break
        current = await RelationshipType.objects.filter(pk=current.derived_from_id).afirst()
    return None


async def _resolve_ontology_context(
    ontology_id, user_id: int | None, *, write: bool = False
) -> OntologyContext:
    ontology = await _get_ontology_or_404(ontology_id)
    if write:
        _check_write_access(ontology, user_id)
    else:
        _check_read_access(ontology, user_id)
    ontology_model = await _get_course_model(ontology)
    settings = await get_effective_settings(ontology_model.name)
    link_type_name = settings["competence_to_element_relationship_type_name"]
    link_type = await find_relationship_type_in_family(
        ontology_model.id, link_type_name
    )
    if link_type is None:
        raise Conflict(
            "В модели онтологии или её импортах отсутствует тип связи "
            f"компетенций с элементами: {link_type_name}"
        )
    weight_field_name = settings["competence_to_element_weight_field_name"]
    weight_definition = await _find_relationship_property_definition(link_type, weight_field_name)
    if weight_definition is None:
        raise Conflict(
            f"Свойство веса связи «{weight_field_name}» не настроено для типа {link_type_name}"
        )
    return OntologyContext(
        ontology=ontology,
        ontology_model=ontology_model,
        settings=settings,
        link_type=link_type,
        weight_definition=weight_definition,
    )


async def _get_element_vertex(
    ontology: Ontology, ontology_model: OntologyModel, settings: dict, element_id
) -> Vertex:
    looked_up_id = _parse_uuid_or_not_found(element_id, "Элемент не найден")
    type_ids = await _resolve_element_type_ids(ontology_model, settings)
    element = (
        await Vertex.objects.filter(
            pk=looked_up_id,
            ontology=ontology,
            type_id__in=type_ids,
        )
        .select_related("type", "type__ontology_model", "ontology")
        .afirst()
    )
    if element is None:
        raise NotFound("Элемент не найден")
    return element


async def resolve_element_context(
    ontology_id, element_id, user_id: int | None, *, write: bool = False
) -> ElementContext:
    ontology_context = await _resolve_ontology_context(ontology_id, user_id, write=write)
    element = await _get_element_vertex(
        ontology_context.ontology,
        ontology_context.ontology_model,
        ontology_context.settings,
        element_id,
    )
    return ElementContext(
        ontology=ontology_context.ontology,
        ontology_model=ontology_context.ontology_model,
        settings=ontology_context.settings,
        element=element,
        link_type=ontology_context.link_type,
        weight_definition=ontology_context.weight_definition,
    )


async def resolve_competence(
    ontology: Ontology, ontology_model: OntologyModel, settings: dict, competence_id
) -> Vertex:
    competence_type_name = settings["competence_type_name"]
    competence_type = await find_vertex_type_in_family(
        ontology_model.id, competence_type_name
    )
    if competence_type is None:
        raise Conflict(
            "В модели онтологии или её импортах отсутствует тип вершины "
            f"компетенции: {competence_type_name}"
        )
    looked_up_id = _parse_uuid_or_not_found(competence_id, "Компетенция не найдена")
    competence = (
        await Vertex.objects.filter(pk=looked_up_id, ontology=ontology, type=competence_type)
        .select_related("type", "type__ontology_model", "ontology")
        .afirst()
    )
    if competence is None:
        raise NotFound("Компетенция не найдена")
    return competence


def _is_finite_number(value) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def normalize_weight(value, weight_field_name: str = "weight"):
    if _is_finite_number(value):
        return value
    if isinstance(value, dict):
        raw_value = value.get(weight_field_name)
        if _is_finite_number(raw_value):
            return raw_value
    return None


def validate_weight(value):
    if not _is_finite_number(value):
        raise ValidationError({"weight": "Вес связи должен быть конечным числом"})
    return value


async def serialize_link(relationship: Relationship, weight_value) -> dict:
    return {
        "id": str(relationship.pk),
        "element_id": str(relationship.target_id),
        "competence_id": str(relationship.source_id),
        "weight": weight_value,
    }


async def _load_weight_map(relationships, weight_definition) -> dict:
    relationship_ids = [relationship.pk for relationship in relationships]
    if not relationship_ids:
        return {}
    weights = {}
    async for assignment in RelationshipPropertyAssignment.objects.filter(
        relationship_id__in=relationship_ids, definition_id=weight_definition.pk
    ).order_by("id"):
        if assignment.relationship_id in weights:
            continue
        weights[assignment.relationship_id] = normalize_weight(
            assignment.value, weight_definition.name
        )
    return weights


async def _list_relationships(ctx: OntologyContext, *, element: Vertex | None = None) -> list[dict]:
    competence_type = await find_vertex_type_in_family(
        ctx.ontology_model.id, ctx.settings["competence_type_name"]
    )
    if competence_type is None:
        return []
    element_type_ids = await _resolve_element_type_ids(
        ctx.ontology_model, ctx.settings
    )
    queryset = Relationship.objects.filter(
        ontology=ctx.ontology,
        type=ctx.link_type,
        source__type_id=competence_type.id,
        target__type_id__in=element_type_ids,
    )
    if element is not None:
        queryset = queryset.filter(target=element)
    relationships = [
        relationship async for relationship in queryset.select_related("source", "target", "type")
        .order_by("id")
    ]
    seen_pairs = set()
    unique_relationships = []
    for relationship in relationships:
        pair = (relationship.target_id, relationship.source_id)
        if pair in seen_pairs:
            continue
        seen_pairs.add(pair)
        unique_relationships.append(relationship)
    weights = await _load_weight_map(unique_relationships, ctx.weight_definition)
    result = []
    for relationship in unique_relationships:
        result.append(await serialize_link(relationship, weights.get(relationship.pk)))
    return result


async def list_ontology_links(ontology_id: str, user_id: int | None) -> list[dict]:
    ctx = await _resolve_ontology_context(ontology_id, user_id)
    return await _list_relationships(ctx)


async def list_element_links(ontology_id: str, element_id: str, user_id: int | None) -> list[dict]:
    ctx = await resolve_element_context(ontology_id, element_id, user_id)
    return await _list_relationships(ctx, element=ctx.element)


async def get_link(ontology_id: str, element_id: str, link_id: str, user_id: int | None) -> dict:
    ctx = await resolve_element_context(ontology_id, element_id, user_id)
    looked_up_id = _parse_uuid_or_not_found(link_id, "Связь не найдена")
    relationship = (
        await Relationship.objects.filter(
            pk=looked_up_id,
            ontology=ctx.ontology,
            type=ctx.link_type,
            target=ctx.element,
        )
        .select_related("source", "target", "type")
        .afirst()
    )
    if relationship is None:
        raise NotFound("Связь не найдена")
    assignment = (
        await RelationshipPropertyAssignment.objects.filter(
            relationship=relationship, definition=ctx.weight_definition
        )
        .order_by("id")
        .afirst()
    )
    weight = (
        normalize_weight(assignment.value, ctx.weight_definition.name)
        if assignment is not None
        else None
    )
    return await serialize_link(relationship, weight)


async def get_link_relationship(link_id: str) -> Relationship:
    looked_up_id = _parse_uuid_or_not_found(link_id, "Связь не найдена")
    relationship = (
        await Relationship.objects.filter(pk=looked_up_id)
        .select_related("source", "target", "ontology", "type", "type__ontology_model")
        .afirst()
    )
    if relationship is None:
        raise NotFound("Связь не найдена")
    return relationship


async def serialize_link_instance(relationship: Relationship) -> dict:
    ontology_model = await _get_course_model(relationship.ontology)
    settings = await get_effective_settings(ontology_model.name)
    weight_field_name = settings["competence_to_element_weight_field_name"]
    weight_definition = await _find_relationship_property_definition(
        relationship.type, weight_field_name
    )
    weight = None
    if weight_definition is not None:
        assignment = (
            await RelationshipPropertyAssignment.objects.filter(
                relationship=relationship, definition=weight_definition
            )
            .order_by("id")
            .afirst()
        )
        if assignment is not None:
            weight = normalize_weight(assignment.value, weight_definition.name)
    return await serialize_link(relationship, weight)


async def _create_weight_assignment(relationship: Relationship, definition, value):
    return await RelationshipPropertyAssignment.objects.acreate(
        relationship=relationship,
        definition=definition,
        value=value,
    )


async def _create_link_relationship(
    ontology: Ontology,
    link_type: RelationshipType,
    competence: Vertex,
    element: Vertex,
) -> Relationship:
    last_error = None
    for _ in range(5):
        name = f"competence_link_{uuid.uuid4().hex[:8]}"
        if await Relationship.objects.filter(ontology=ontology, name=name).aexists():
            continue
        try:
            return await Relationship.objects.acreate(
                name=name,
                ontology=ontology,
                type=link_type,
                source=competence,
                target=element,
            )
        except IntegrityError as exc:
            last_error = exc
    raise Conflict("Не удалось создать связь компетенции с элементом") from last_error


async def create_link(ontology_id: str, element_id: str, payload: dict, user_id: int | None) -> dict:
    ctx = await resolve_element_context(ontology_id, element_id, user_id, write=True)
    payload = payload if isinstance(payload, dict) else {}
    raw_competence_id = payload.get("competence_id")
    if raw_competence_id is None:
        raise ValidationError({"competence_id": "Обязательное поле"})
    competence_uuid = _parse_uuid_field(raw_competence_id, "competence_id")
    competence = await resolve_competence(
        ctx.ontology, ctx.ontology_model, ctx.settings, competence_uuid
    )
    if "weight" not in payload or payload.get("weight") is None:
        raise ValidationError({"weight": "Обязательное поле"})
    weight = validate_weight(payload.get("weight"))

    if await Relationship.objects.filter(
        ontology=ctx.ontology,
        type=ctx.link_type,
        source=competence,
        target=ctx.element,
    ).aexists():
        raise Conflict("Связь уже существует")

    relationship = await _create_link_relationship(
        ctx.ontology, ctx.link_type, competence, ctx.element
    )
    try:
        await _create_weight_assignment(relationship, ctx.weight_definition, weight)
    except Exception:
        await relationship.adelete()
        raise

    return await serialize_link(relationship, weight)


async def update_link(
    ontology_id: str, element_id: str, link_id: str, payload: dict, user_id: int | None
) -> dict:
    ctx = await resolve_element_context(ontology_id, element_id, user_id, write=True)
    looked_up_id = _parse_uuid_or_not_found(link_id, "Связь не найдена")
    relationship = (
        await Relationship.objects.filter(
            pk=looked_up_id,
            ontology=ctx.ontology,
            type=ctx.link_type,
            target=ctx.element,
        )
        .select_related("source", "target", "type")
        .afirst()
    )
    if relationship is None:
        raise NotFound("Связь не найдена")
    payload = payload if isinstance(payload, dict) else {}
    if "weight" not in payload or payload.get("weight") is None:
        raise ValidationError({"weight": "Обязательное поле"})
    weight = validate_weight(payload.get("weight"))

    assignment = (
        await RelationshipPropertyAssignment.objects.filter(
            relationship=relationship, definition=ctx.weight_definition
        )
        .order_by("id")
        .afirst()
    )
    if assignment is None:
        await _create_weight_assignment(relationship, ctx.weight_definition, weight)
    else:
        assignment.value = weight
        await assignment.asave(update_fields=["value"])
    return await serialize_link(relationship, weight)


async def delete_link(ontology_id: str, element_id: str, link_id: str, user_id: int | None) -> None:
    ctx = await resolve_element_context(ontology_id, element_id, user_id, write=True)
    looked_up_id = _parse_uuid_or_not_found(link_id, "Связь не найдена")
    relationship = await Relationship.objects.filter(
        pk=looked_up_id,
        ontology=ctx.ontology,
        type=ctx.link_type,
        target=ctx.element,
    ).afirst()
    if relationship is None:
        raise NotFound("Связь не найдена")
    await relationship.adelete()
