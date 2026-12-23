from adrf import mixins
from adrf import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotAuthenticated
from rest_framework.exceptions import PermissionDenied
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from at_ontology.apps.ontology.models import Ontology
from at_ontology.apps.ontology.models import Relationship
from at_ontology.apps.ontology_model.models import OntologyModel
from at_ontology_competence_links.apps.competence_links import service
from at_ontology_competence_links.apps.competence_links.serializers import CompetenceLinkSerializer
from at_ontology_competence_links.utils.mixins import ComponentMixin
from at_ontology_structure.apps.course_structure.compatibility import default_model_settings
from at_ontology_structure.apps.course_structure.models import OntologyModelSettings
from at_ontology_structure.apps.course_structure.serializers import OntologyModelSerializer
from at_ontology_structure.apps.course_structure.serializers import OntologyModelSettingsSerializer
from at_ontology_structure.apps.course_structure.serializers import OntologySerializer


def request_user_id(request) -> int | None:
    user = request.user
    if getattr(user, "is_authenticated", False):
        return int(user.pk)
    return None


def require_superuser(request) -> None:
    user = request.user
    if not getattr(user, "is_authenticated", False):
        raise NotAuthenticated("Требуется авторизация")
    if not getattr(user, "is_superuser", False):
        raise PermissionDenied("Требуются права суперпользователя")


class OntologyModelViewSet(viewsets.GenericViewSet, mixins.ListModelMixin, ComponentMixin):
    component_name = "ATOntologyCompetenceLinks"
    queryset = OntologyModel.objects.all().order_by("name")
    serializer_class = OntologyModelSerializer
    http_method_names = ["get", "head", "options"]

    async def alist(self, request, *args, **kwargs):
        models = [model async for model in OntologyModel.objects.all().order_by("name")]
        data = await self.get_serializer(models, many=True).adata
        if request.query_params.get("compatible") == "true":
            data = [item for item in data if item["compatible"]]
        return Response(data)

    @action(methods=["GET"], detail=True, url_path="vertex-types")
    async def vertex_types(self, request, pk=None):
        return Response(await service.get_model_vertex_type_names(pk))

    @action(methods=["GET"], detail=True, url_path="relationship-types")
    async def relationship_types(self, request, pk=None):
        return Response(await service.get_model_relationship_type_names(pk))

    @action(methods=["GET"], detail=True, url_path="properties")
    async def properties(self, request, pk=None):
        type_name = request.query_params.get("type_name")
        if not type_name:
            raise ValidationError({"type_name": "Обязательное поле"})
        return Response(await service.get_model_type_property_names(pk, type_name))


class OntologyViewSet(
    viewsets.GenericViewSet,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    ComponentMixin,
):
    component_name = "ATOntologyCompetenceLinks"
    queryset = Ontology.objects.all()
    serializer_class = OntologySerializer
    http_method_names = ["get", "head", "options"]

    async def alist(self, request, *args, **kwargs):
        raw_values = request.query_params.getlist("models")
        model_names = [
            name.strip()
            for raw_value in raw_values
            for name in raw_value.split(",")
            if name.strip()
        ] or None
        data = await service.list_ontologies_data(request_user_id(request), model_names=model_names)
        return Response(data)

    async def aretrieve(self, request, ontology_pk=None, pk=None):
        data = await service.get_ontology_detail(str(pk), request_user_id(request))
        return Response(data)

    @action(methods=["GET"], detail=True)
    async def tree(self, request, pk=None):
        data = await service.get_course_structure(str(pk), request_user_id(request))
        return Response(data)

    @action(methods=["GET"], detail=True)
    async def competencies(self, request, pk=None):
        data = await service.get_competence_structure(str(pk), request_user_id(request))
        return Response(data)

    @action(methods=["GET"], detail=True, url_path="competence-links")
    async def competence_links(self, request, pk=None):
        data = await service.list_ontology_links(str(pk), request_user_id(request))
        return Response(data)


class CompetenceLinkViewSet(viewsets.ModelViewSet, ComponentMixin):
    component_name = "ATOntologyCompetenceLinks"
    queryset = Relationship.objects.all()
    serializer_class = CompetenceLinkSerializer
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["ontology_id"] = str(self.kwargs.get("ontology_pk"))
        context["element_id"] = str(self.kwargs.get("element_pk"))
        return context

    async def aget_queryset(self):
        return Relationship.objects.filter(
            ontology_id=self.kwargs.get("ontology_pk"),
            target_id=self.kwargs.get("element_pk"),
        )

    async def alist(self, request, ontology_pk=None, element_pk=None, **kwargs):
        data = await service.list_element_links(
            str(ontology_pk),
            str(element_pk),
            request_user_id(request),
        )
        return Response(data)

    async def aretrieve(self, request, pk=None, ontology_pk=None, element_pk=None, **kwargs):
        data = await service.get_link(
            str(ontology_pk),
            str(element_pk),
            str(pk),
            request_user_id(request),
        )
        return Response(data)

    async def perform_adestroy(self, instance):
        await service.delete_link(
            str(self.kwargs.get("ontology_pk")),
            str(self.kwargs.get("element_pk")),
            str(instance.pk),
            request_user_id(self.request),
        )


class OntologyModelSettingsViewSet(viewsets.ModelViewSet, ComponentMixin):
    component_name = "ATOntologyCompetenceLinks"
    queryset = OntologyModelSettings.objects.all().order_by("ontology_model_name")
    serializer_class = OntologyModelSettingsSerializer

    async def alist(self, request, *args, **kwargs):
        settings = [
            item async for item in OntologyModelSettings.objects.all().order_by(
                "ontology_model_name"
            )
        ]
        data = await self.get_serializer(settings, many=True).adata
        return Response(data)

    async def perform_acreate(self, serializer):
        require_superuser(self.request)
        await serializer.asave()

    async def perform_aupdate(self, serializer):
        require_superuser(self.request)
        await serializer.asave()

    async def perform_adestroy(self, instance):
        require_superuser(self.request)
        await instance.adelete()

    @action(methods=["GET"], detail=False, url_path="defaults")
    async def defaults(self, request):
        return Response(default_model_settings())
