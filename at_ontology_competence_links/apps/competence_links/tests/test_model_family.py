import uuid

from django.test import TestCase
from rest_framework.exceptions import NotFound

from at_ontology.apps.ontology.models import Vertex
from at_ontology.apps.ontology_model.models import OntologyModel
from at_ontology.apps.ontology_model.models import VertexType
from at_ontology_structure.apps.course_structure import service as structure_service
from at_ontology_competence_links.apps.competence_links import service
from at_ontology_competence_links.apps.competence_links.tests.helpers import load_test_models


class ModelFamilyCompetenceLinksTest(TestCase):
    databases = {"default", "ontology", "structure"}

    @classmethod
    def setUpTestData(cls):
        cls.model = load_test_models()
        cls.child_model = OntologyModel.objects.create(
            name="links-family-child-model"
        )
        cls.child_model.imports.add(cls.model)

    async def _create_ontology(self, prefix="links-family"):
        return await structure_service.create_ontology(
            {
                "name": f"{prefix}-{uuid.uuid4().hex[:8]}",
                "ontology_model_id": str(self.child_model.id),
                "is_public": True,
            },
            user_id=None,
        )

    async def _create_element(self, ontology_id):
        return await structure_service.create_element(
            ontology_id,
            {"type": "topic", "label": "Тема"},
            user_id=1,
        )

    async def _create_competence_vertex(self, ontology_id, name, label):
        competence_type = await VertexType.objects.aget(
            ontology_model=self.model,
            name="CourceDiscipline.vertex_types.Competence",
        )
        return await Vertex.objects.acreate(
            ontology_id=ontology_id,
            type=competence_type,
            name=name,
            label=label,
        )

    async def test_link_crud_for_types_from_imported_model(self):
        ontology = await self._create_ontology()
        element = await self._create_element(ontology["id"])
        competence = await self._create_competence_vertex(
            ontology["id"], "family-comp-1", "FAM-1"
        )

        created = await service.create_link(
            ontology["id"],
            element["id"],
            {"competence_id": str(competence.id), "weight": 75},
            user_id=None,
        )
        assert created["element_id"] == element["id"]
        assert created["competence_id"] == str(competence.id)
        assert created["weight"] == 75

        element_links = await service.list_element_links(
            ontology["id"], element["id"], user_id=None
        )
        assert [item["id"] for item in element_links] == [created["id"]]
        ontology_links = await service.list_ontology_links(
            ontology["id"], user_id=None
        )
        assert [item["id"] for item in ontology_links] == [created["id"]]

        updated = await service.update_link(
            ontology["id"],
            element["id"],
            created["id"],
            {"weight": 90},
            user_id=None,
        )
        assert updated["weight"] == 90
        got = await service.get_link(
            ontology["id"], element["id"], created["id"], user_id=None
        )
        assert got["weight"] == 90
        await service.delete_link(
            ontology["id"], element["id"], created["id"], user_id=None
        )
        assert await service.list_ontology_links(ontology["id"], user_id=None) == []

    async def test_foreign_model_entities_are_not_resolved(self):
        ontology = await self._create_ontology("links-family-foreign")
        element = await self._create_element(ontology["id"])
        foreign_model = await OntologyModel.objects.acreate(
            name=f"links-foreign-model-{uuid.uuid4().hex[:8]}"
        )
        foreign_competence_type = await VertexType.objects.acreate(
            ontology_model=foreign_model,
            name="CourceDiscipline.vertex_types.Competence",
        )
        foreign_competence = await Vertex.objects.acreate(
            ontology_id=ontology["id"],
            type=foreign_competence_type,
            name="foreign-competence",
        )
        with self.assertRaises(NotFound):
            await service.create_link(
                ontology["id"],
                element["id"],
                {"competence_id": str(foreign_competence.id), "weight": 10},
                user_id=None,
            )

        foreign_element_type = await VertexType.objects.acreate(
            ontology_model=foreign_model,
            name="CourceDiscipline.vertex_types.Topic",
        )
        foreign_element = await Vertex.objects.acreate(
            ontology_id=ontology["id"],
            type=foreign_element_type,
            name="foreign-element",
        )
        with self.assertRaises(NotFound):
            await service.list_element_links(
                ontology["id"], str(foreign_element.id), user_id=None
            )
