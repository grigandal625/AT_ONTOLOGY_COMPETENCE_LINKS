from adrf.routers import DefaultRouter
from django.urls import include
from django.urls import path

from at_ontology_competence_links.apps.competence_links.views import CompetenceLinkViewSet
from at_ontology_competence_links.apps.competence_links.views import OntologyModelSettingsViewSet
from at_ontology_competence_links.apps.competence_links.views import OntologyModelViewSet
from at_ontology_competence_links.apps.competence_links.views import OntologyViewSet

router = DefaultRouter()
router.register(r"ontology-models", OntologyModelViewSet, basename="ontology-models")
router.register(r"ontologies", OntologyViewSet, basename="ontologies")
router.register(
    r"ontology-model-settings",
    OntologyModelSettingsViewSet,
    basename="ontology-model-settings",
)

competence_link_list_view = CompetenceLinkViewSet.as_view({"get": "alist", "post": "acreate"})
competence_link_detail_view = CompetenceLinkViewSet.as_view(
    {"get": "aretrieve", "patch": "partial_aupdate", "delete": "adestroy"}
)

urlpatterns = [
    path(
        "ontologies/<uuid:ontology_pk>/elements/<uuid:element_pk>/competence-links/",
        competence_link_list_view,
        name="element-competence-links",
    ),
    path(
        "ontologies/<uuid:ontology_pk>/elements/<uuid:element_pk>/competence-links/<uuid:pk>/",
        competence_link_detail_view,
        name="element-competence-link-detail",
    ),
    path("", include(router.urls)),
]
