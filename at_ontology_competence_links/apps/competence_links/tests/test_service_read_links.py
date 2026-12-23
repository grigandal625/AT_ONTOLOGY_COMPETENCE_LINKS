import uuid

from asgiref.sync import async_to_sync
from django.test import TestCase
from rest_framework.exceptions import NotFound

from at_ontology.apps.ontology.models import Ontology
from at_ontology.apps.ontology.models import Relationship
from at_ontology.apps.ontology.models import RelationshipPropertyAssignment
from at_ontology.apps.ontology.models import Vertex
from at_ontology.apps.ontology_model.models import RelationshipType
from at_ontology.apps.ontology_model.models import RelationshipTypePropertyDefinition
from at_ontology.apps.ontology_model.models import VertexType
from at_ontology_competence_links.apps.competence_links import service
from at_ontology_competence_links.apps.competence_links.tests.helpers import create_test_competence
from at_ontology_competence_links.apps.competence_links.tests.helpers import create_test_element
from at_ontology_competence_links.apps.competence_links.tests.helpers import create_test_ontology


class LinkReadServiceTest(TestCase):
    databases = {"default", "ontology", "structure"}

    @classmethod
    def setUpTestData(cls):
        from at_ontology_competence_links.apps.competence_links.tests.helpers import load_test_models

        cls.model = load_test_models()

    def setUp(self):
        self.ontology = create_test_ontology("ReadLinksCourse")
        self.first_element = create_test_element(self.ontology["id"], "topic", "Topic1", user_id=1)
        self.second_element = create_test_element(self.ontology["id"], "topic", "Topic2", user_id=1)
        self.first_competence = create_test_competence(self.ontology["id"], "A-1", "Desc A")
        self.second_competence = create_test_competence(self.ontology["id"], "B-2", "Desc B")
        self.link_type = RelationshipType.objects.get(
            ontology_model=self.model,
            name="CourceDiscipline.relationship_types.CompetenceToElement",
        )
        self.weight_definition = RelationshipTypePropertyDefinition.objects.get(
            relationship_type=self.link_type, name="weight"
        )

    def test_normalize_weight(self):
        assert service.normalize_weight(75) == 75
        assert service.normalize_weight(75.5) == 75.5
        assert service.normalize_weight({"weight": 80}) == 80
        assert service.normalize_weight({"custom_weight": 80}, "custom_weight") == 80
        assert service.normalize_weight(True) is None
        assert service.normalize_weight("75") is None
        assert service.normalize_weight(None) is None
        assert service.normalize_weight({"weight": "80"}) is None
        assert service.normalize_weight([75]) is None

    def test_list_element_and_ontology_links_with_dedup_and_normalization(self):
        first = async_to_sync(service.create_link)(
            self.ontology["id"],
            self.first_element["id"],
            {"competence_id": self.first_competence["id"], "weight": 75},
            None,
        )
        second = async_to_sync(service.create_link)(
            self.ontology["id"],
            self.second_element["id"],
            {"competence_id": self.second_competence["id"], "weight": 80},
            None,
        )
        assert second["weight"] == 80

        ontology = Ontology.objects.get(pk=self.ontology["id"])
        first_id = uuid.UUID("00000000-0000-0000-0000-000000000001")
        second_id = uuid.UUID("00000000-0000-0000-0000-000000000002")
        duplicate_one = Relationship.objects.create(
            id=first_id,
            name="legacy_dup_one",
            ontology=ontology,
            type=self.link_type,
            source_id=self.first_competence["id"],
            target_id=self.first_element["id"],
        )
        duplicate_two = Relationship.objects.create(
            id=second_id,
            name="legacy_dup_two",
            ontology=ontology,
            type=self.link_type,
            source_id=self.first_competence["id"],
            target_id=self.first_element["id"],
        )
        RelationshipPropertyAssignment.objects.create(
            relationship=duplicate_one, definition=self.weight_definition, value={"weight": 60}
        )
        RelationshipPropertyAssignment.objects.create(
            relationship=duplicate_two, definition=self.weight_definition, value="bad"
        )

        element_links = async_to_sync(service.list_element_links)(
            self.ontology["id"], self.first_element["id"], None
        )
        assert len(element_links) == 1
        assert element_links[0]["id"] == str(first_id)
        assert element_links[0]["weight"] == 60
        assert element_links[0]["competence_id"] == self.first_competence["id"]

        all_links = async_to_sync(service.list_ontology_links)(self.ontology["id"], None)
        assert len(all_links) == 2
        assert {item["id"] for item in all_links} == {str(first_id), second["id"]}
        by_competence = {item["competence_id"]: item for item in all_links}
        assert by_competence[self.second_competence["id"]]["weight"] == 80
        assert [item["id"] for item in all_links] == sorted(item["id"] for item in all_links)

        missing_weight = Relationship.objects.create(
            name="legacy_without_weight",
            ontology=ontology,
            type=self.link_type,
            source_id=self.second_competence["id"],
            target_id=self.first_element["id"],
        )
        links_again = async_to_sync(service.list_element_links)(
            self.ontology["id"], self.first_element["id"], None
        )
        by_id = {item["id"]: item for item in links_again}
        assert by_id[str(missing_weight.pk)]["weight"] is None

    def test_get_link_and_element_scope(self):
        created = async_to_sync(service.create_link)(
            self.ontology["id"],
            self.first_element["id"],
            {"competence_id": self.first_competence["id"], "weight": 75},
            None,
        )
        fetched = async_to_sync(service.get_link)(
            self.ontology["id"], self.first_element["id"], created["id"], None
        )
        assert fetched == created
        with self.assertRaises(NotFound):
            async_to_sync(service.get_link)(
                self.ontology["id"], self.second_element["id"], created["id"], None
            )
        with self.assertRaises(NotFound):
            async_to_sync(service.get_link)(
                self.ontology["id"], self.first_element["id"], "00000000-0000-0000-0000-000000000000", None
            )
        with self.assertRaises(NotFound):
            async_to_sync(service.list_element_links)(
                self.ontology["id"], "00000000-0000-0000-0000-000000000000", None
            )

    def test_wrong_element_and_competence_types_or_ontologies(self):
        other = create_test_ontology("OtherLinksCourse")
        other_element = create_test_element(other["id"], "topic", "OtherTopic", user_id=1)
        other_competence = create_test_competence(other["id"], "O-1")
        with self.assertRaises(NotFound):
            async_to_sync(service.create_link)(
                self.ontology["id"],
                other_element["id"],
                {"competence_id": self.first_competence["id"], "weight": 10},
                None,
            )
        with self.assertRaises(NotFound):
            async_to_sync(service.create_link)(
                self.ontology["id"],
                self.first_element["id"],
                {"competence_id": other_competence["id"], "weight": 10},
                None,
            )

        ontology_obj = Ontology.objects.get(pk=self.ontology["id"])
        competence_type = VertexType.objects.get(
            ontology_model=self.model, name="CourceDiscipline.vertex_types.Competence"
        )
        non_element = Vertex.objects.create(
            ontology=ontology_obj, type=competence_type, name="not_a_course_element", label="NotElement"
        )
        created = async_to_sync(service.create_link)(
            self.ontology["id"],
            self.first_element["id"],
            {"competence_id": self.first_competence["id"], "weight": 10},
            None,
        )
        relation = Relationship.objects.get(pk=created["id"])
        relation.target = non_element
        relation.save(update_fields=["target"])
        with self.assertRaises(NotFound):
            async_to_sync(service.get_link)(
                self.ontology["id"], str(non_element.pk), created["id"], None
            )
        assert async_to_sync(service.list_element_links)(
            self.ontology["id"], self.first_element["id"], None
        ) == []
