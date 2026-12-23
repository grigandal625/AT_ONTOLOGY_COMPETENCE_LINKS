import math
from unittest.mock import AsyncMock
from unittest.mock import patch

from asgiref.sync import async_to_sync
from django.test import TestCase
from rest_framework.exceptions import NotAuthenticated
from rest_framework.exceptions import NotFound
from rest_framework.exceptions import ValidationError

from at_ontology.apps.ontology.models import Ontology
from at_ontology.apps.ontology.models import Relationship
from at_ontology.apps.ontology.models import RelationshipPropertyAssignment
from at_ontology.apps.ontology.models import Vertex
from at_ontology.apps.ontology_model.models import OntologyModel
from at_ontology.apps.ontology_model.models import RelationshipType
from at_ontology.apps.ontology_model.models import RelationshipTypePropertyDefinition
from at_ontology.apps.ontology_model.models import VertexType
from at_ontology.apps.ontology_model.models import VertexTypePropertyDefinition
from at_ontology_structure.apps.course_structure.exceptions import Conflict
from at_ontology_structure.apps.course_structure.models import OntologyModelSettings
from at_ontology_competence_links.apps.competence_links import service
from at_ontology_competence_links.apps.competence_links.tests.helpers import create_test_competence
from at_ontology_competence_links.apps.competence_links.tests.helpers import create_test_element
from at_ontology_competence_links.apps.competence_links.tests.helpers import create_test_ontology


class LinkServiceTestCase(TestCase):
    databases = {"default", "ontology", "structure"}

    @classmethod
    def setUpTestData(cls):
        from at_ontology_competence_links.apps.competence_links.tests.helpers import load_test_models

        cls.model = load_test_models()

    def setUp(self):
        self.ontology = create_test_ontology("LinksCourse")
        self.element = create_test_element(self.ontology["id"], "topic", "Topic", user_id=1)
        self.competence = create_test_competence(self.ontology["id"], "A-1", "Описание A")

    def create_link(self, ontology_id=None, element_id=None, competence_id=None, weight=75, user_id=None):
        payload = {
            "competence_id": competence_id or self.competence["id"],
            "weight": weight,
        }
        return async_to_sync(service.create_link)(
            ontology_id or self.ontology["id"],
            element_id or self.element["id"],
            payload,
            user_id,
        )

    def default_link_type(self):
        return RelationshipType.objects.get(
            ontology_model=self.model,
            name="CourceDiscipline.relationship_types.CompetenceToElement",
        )

    def default_weight_definition(self):
        return RelationshipTypePropertyDefinition.objects.get(
            relationship_type=self.default_link_type(), name="weight"
        )


class LinkCrudServiceTest(LinkServiceTestCase):
    def test_create_link_stores_relationship_and_weight(self):
        result = self.create_link(weight=75)
        assert set(result) == {"id", "element_id", "competence_id", "weight"}
        assert result["element_id"] == self.element["id"]
        assert result["competence_id"] == self.competence["id"]
        assert result["weight"] == 75

        relationship = Relationship.objects.get(pk=result["id"])
        assert str(relationship.ontology_id) == self.ontology["id"]
        assert relationship.type_id == self.default_link_type().id
        assert str(relationship.source_id) == self.competence["id"]
        assert str(relationship.target_id) == self.element["id"]
        assert relationship.name.startswith("competence_link_")
        assert len(relationship.name) == len("competence_link_") + 8

        assignment = RelationshipPropertyAssignment.objects.get(relationship=relationship)
        assert assignment.definition_id == self.default_weight_definition().id
        assert assignment.value == 75

        float_result = self.create_link(
            competence_id=create_test_competence(self.ontology["id"], "B-2")["id"],
            weight=75.5,
        )
        assert float_result["weight"] == 75.5
        float_relationship = Relationship.objects.get(pk=float_result["id"])
        assert RelationshipPropertyAssignment.objects.get(relationship=float_relationship).value == 75.5

    def test_create_duplicate_and_validation_errors(self):
        self.create_link()
        with self.assertRaises(Conflict):
            self.create_link()

        other_competence = create_test_competence(self.ontology["id"], "B-2")
        for bad_weight in ("75", True, None, float("nan"), float("inf")):
            with self.assertRaises(ValidationError) as ctx:
                self.create_link(competence_id=other_competence["id"], weight=bad_weight)
            assert "weight" in ctx.exception.detail
        with self.assertRaises(ValidationError):
            async_to_sync(service.create_link)(
                self.ontology["id"], self.element["id"], {"weight": 10}, None
            )
        with self.assertRaises(ValidationError):
            async_to_sync(service.create_link)(
                self.ontology["id"], self.element["id"], {"competence_id": "bad", "weight": 10}, None
            )
        with self.assertRaises(NotFound):
            self.create_link(
                competence_id="00000000-0000-0000-0000-000000000000",
                weight=10,
            )

    def test_create_compensates_relationship_on_assignment_failure(self):
        with patch.object(
            service,
            "_create_weight_assignment",
            new=AsyncMock(side_effect=Exception("boom")),
        ):
            with self.assertRaises(Exception):
                self.create_link()
        ontology = Ontology.objects.get(pk=self.ontology["id"])
        assert Relationship.objects.filter(ontology=ontology).count() == 0
        assert RelationshipPropertyAssignment.objects.filter(
            relationship__ontology=ontology
        ).count() == 0

    def test_update_link_weight_and_legacy_link(self):
        created = self.create_link(weight=75)
        updated = async_to_sync(service.update_link)(
            self.ontology["id"],
            self.element["id"],
            created["id"],
            {"weight": 90.5},
            None,
        )
        assert updated["weight"] == 90.5
        assert updated["id"] == created["id"]
        assignment = RelationshipPropertyAssignment.objects.get(relationship_id=created["id"])
        assert assignment.value == 90.5
        assert RelationshipPropertyAssignment.objects.filter(relationship_id=created["id"]).count() == 1

        ontology_obj = Ontology.objects.get(pk=self.ontology["id"])
        legacy_relationship = Relationship.objects.create(
            name="legacy_link",
            ontology=ontology_obj,
            type=self.default_link_type(),
            source_id=self.competence["id"],
            target_id=create_test_element(self.ontology["id"], "section", "Section")["id"],
        )
        legacy_element = legacy_relationship.target
        legacy_updated = async_to_sync(service.update_link)(
            self.ontology["id"],
            str(legacy_element.pk),
            str(legacy_relationship.pk),
            {"weight": 55},
            None,
        )
        assert legacy_updated["weight"] == 55
        assert RelationshipPropertyAssignment.objects.filter(
            relationship=legacy_relationship, definition=self.default_weight_definition(), value=55
        ).exists()

        with self.assertRaises(ValidationError):
            async_to_sync(service.update_link)(
                self.ontology["id"], self.element["id"], created["id"], {}, None
            )
        with self.assertRaises(ValidationError):
            async_to_sync(service.update_link)(
                self.ontology["id"], self.element["id"], created["id"], {"weight": False}, None
            )
        with self.assertRaises(NotFound):
            async_to_sync(service.update_link)(
                self.ontology["id"],
                legacy_element.pk,
                created["id"],
                {"weight": 10},
                None,
            )

    def test_delete_link_cascades(self):
        created = self.create_link(weight=75)
        second = self.create_link(
            competence_id=create_test_competence(self.ontology["id"], "B-2")["id"],
            weight=80,
        )
        assert async_to_sync(service.delete_link)(
            self.ontology["id"], self.element["id"], created["id"], None
        ) is None
        assert not Relationship.objects.filter(pk=created["id"]).exists()
        assert Relationship.objects.filter(pk=second["id"]).exists()
        assert RelationshipPropertyAssignment.objects.filter(relationship_id=created["id"]).count() == 0
        with self.assertRaises(NotFound):
            async_to_sync(service.delete_link)(
                self.ontology["id"], self.element["id"], created["id"], None
            )


class LinkSettingsAndAccessTest(LinkServiceTestCase):
    def test_settings_driven_names(self):
        custom_competence_type = VertexType.objects.create(
            ontology_model=self.model, name="Test.CustomCompetence", label="Custom"
        )
        VertexTypePropertyDefinition.objects.create(
            vertex_type=custom_competence_type, name="custom_code", allows_multiple=False
        )
        VertexTypePropertyDefinition.objects.create(
            vertex_type=custom_competence_type, name="custom_description", allows_multiple=False
        )
        custom_link_type = RelationshipType.objects.create(
            ontology_model=self.model, name="Test.CustomCompetenceToElement"
        )
        RelationshipTypePropertyDefinition.objects.create(
            relationship_type=custom_link_type, name="custom_weight", allows_multiple=False
        )
        OntologyModelSettings.objects.create(
            ontology_model_name=self.model.name,
            competence_type_name="Test.CustomCompetence",
            competence_code_field_name="custom_code",
            competence_description_field_name="custom_description",
            competence_to_element_relationship_type_name="Test.CustomCompetenceToElement",
            competence_to_element_weight_field_name="custom_weight",
        )
        ontology = create_test_ontology("CustomLinksCourse")
        element = create_test_element(ontology["id"], "topic", "Topic", user_id=1)
        competence = create_test_competence(ontology["id"], "C-1", "Custom")
        result = async_to_sync(service.create_link)(
            ontology["id"],
            element["id"],
            {"competence_id": competence["id"], "weight": 42.5},
            None,
        )
        relationship = Relationship.objects.get(pk=result["id"])
        assert relationship.type_id == custom_link_type.id
        assignment = RelationshipPropertyAssignment.objects.get(relationship=relationship)
        assert assignment.definition.name == "custom_weight"
        assert assignment.value == 42.5
        assert async_to_sync(service.get_link)(
            ontology["id"], element["id"], result["id"], None
        )["weight"] == 42.5

    def test_missing_configured_relationship_or_weight_definition_conflict(self):
        OntologyModelSettings.objects.create(ontology_model_name=self.model.name)
        ontology = create_test_ontology("ConflictLinksCourse")
        element = create_test_element(ontology["id"], "topic", "Topic", user_id=1)
        competence = create_test_competence(ontology["id"], "C-1")
        settings = OntologyModelSettings.objects.get(ontology_model_name=self.model.name)
        settings.competence_to_element_weight_field_name = "missing_weight"
        settings.save(update_fields=["competence_to_element_weight_field_name"])
        with self.assertRaises(Conflict):
            async_to_sync(service.create_link)(
                ontology["id"],
                element["id"],
                {"competence_id": competence["id"], "weight": 10},
                None,
            )
        settings.competence_to_element_relationship_type_name = "Missing.LinkType"
        settings.save(update_fields=["competence_to_element_relationship_type_name"])
        with self.assertRaises(Conflict):
            async_to_sync(service.create_link)(
                ontology["id"],
                element["id"],
                {"competence_id": competence["id"], "weight": 10},
                None,
            )

    def test_access_rules(self):
        open_created = self.create_link(weight=10)
        assert async_to_sync(service.get_link)(
            self.ontology["id"], self.element["id"], open_created["id"], None
        )["weight"] == 10

        personal = create_test_ontology("PersonalLinksCourse", user_id=42, is_public=False)
        personal_element = create_test_element(personal["id"], "topic", "PersonalTopic", user_id=42)
        personal_competence = create_test_competence(personal["id"], "P-1", user_id=42)
        created = async_to_sync(service.create_link)(
            personal["id"],
            personal_element["id"],
            {"competence_id": personal_competence["id"], "weight": 20},
            42,
        )
        with self.assertRaises(NotFound):
            async_to_sync(service.list_element_links)(personal["id"], personal_element["id"], None)
        with self.assertRaises(NotFound):
            async_to_sync(service.list_element_links)(personal["id"], personal_element["id"], 7)
        with self.assertRaises(NotAuthenticated):
            async_to_sync(service.create_link)(
                personal["id"],
                personal_element["id"],
                {"competence_id": personal_competence["id"], "weight": 30},
                None,
            )
        with self.assertRaises(NotFound):
            async_to_sync(service.create_link)(
                personal["id"],
                personal_element["id"],
                {"competence_id": personal_competence["id"], "weight": 30},
                7,
            )
        owner_list = async_to_sync(service.list_element_links)(
            personal["id"], personal_element["id"], 42
        )
        assert [item["id"] for item in owner_list] == [created["id"]]
        async_to_sync(service.update_link)(
            personal["id"], personal_element["id"], created["id"], {"weight": 25}, 42
        )
        async_to_sync(service.delete_link)(
            personal["id"], personal_element["id"], created["id"], 42
        )
