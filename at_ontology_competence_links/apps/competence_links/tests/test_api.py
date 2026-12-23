from django.test import TestCase
from rest_framework.test import APIClient

from at_ontology.apps.ontology.models import Relationship
from at_ontology.apps.ontology.models import RelationshipPropertyAssignment
from at_ontology.apps.ontology_model.models import RelationshipType
from at_ontology.apps.ontology_model.models import RelationshipTypePropertyDefinition
from at_ontology_competence_links.apps.competence_links.tests.helpers import create_test_competence
from at_ontology_competence_links.apps.competence_links.tests.helpers import create_test_element
from at_ontology_competence_links.apps.competence_links.tests.helpers import create_test_ontology
from at_ontology_competence_links.apps.competence_links.tests.helpers import load_test_models


class CompetenceLinksAPITestCase(TestCase):
    databases = {"default", "ontology", "structure"}

    @classmethod
    def setUpTestData(cls):
        cls.model = load_test_models()

    def setUp(self):
        self.client = APIClient()
        self.ontology = create_test_ontology("ApiLinksCourse")
        self.element = create_test_element(self.ontology["id"], "topic", "Topic", user_id=1)
        self.other_element = create_test_element(self.ontology["id"], "section", "Section", user_id=1)
        self.competence = create_test_competence(self.ontology["id"], "A-1", "Описание A")
        self.other_competence = create_test_competence(self.ontology["id"], "B-2", "Описание B")

    def links_url(self, element_id=None, ontology_id=None):
        return (
            f"/api/ontologies/{ontology_id or self.ontology['id']}/elements/"
            f"{element_id or self.element['id']}/competence-links/"
        )

    def test_listing_structure_and_link_crud(self):
        response = self.client.get("/api/ontology-models/?compatible=true")
        assert response.status_code == 200
        assert self.model.name in [item["name"] for item in response.json()]
        response = self.client.get(f"/api/ontologies/?models={self.model.name}")
        assert response.status_code == 200
        assert [item["id"] for item in response.json()["public"]] == [self.ontology["id"]]
        assert self.client.get(f"/api/ontologies/{self.ontology['id']}/").status_code == 200
        tree = self.client.get(f"/api/ontologies/{self.ontology['id']}/tree/")
        assert tree.status_code == 200
        assert tree.json()["tree"]
        competencies = self.client.get(f"/api/ontologies/{self.ontology['id']}/competencies/")
        assert competencies.status_code == 200
        assert competencies.json()["tree"][0]["code"] == "A-1"

        response = self.client.post(
            self.links_url(),
            {"competence_id": self.competence["id"], "weight": 75},
            format="json",
        )
        assert response.status_code == 201, response.content
        body = response.json()
        assert set(body) == {"id", "element_id", "competence_id", "weight"}
        assert body["element_id"] == self.element["id"]
        assert body["competence_id"] == self.competence["id"]
        assert body["weight"] == 75

        relationship = Relationship.objects.get(pk=body["id"])
        assert relationship.name.startswith("competence_link_")
        link_type = RelationshipType.objects.get(
            ontology_model=self.model,
            name="CourceDiscipline.relationship_types.CompetenceToElement",
        )
        assert relationship.type_id == link_type.id
        weight_definition = RelationshipTypePropertyDefinition.objects.get(
            relationship_type=link_type, name="weight"
        )
        assert RelationshipPropertyAssignment.objects.get(
            relationship=relationship, definition=weight_definition, value=75
        )

        list_response = self.client.get(self.links_url())
        assert list_response.status_code == 200
        assert [item["id"] for item in list_response.json()] == [body["id"]]
        all_response = self.client.get(f"/api/ontologies/{self.ontology['id']}/competence-links/")
        assert all_response.status_code == 200
        assert [item["id"] for item in all_response.json()] == [body["id"]]

        detail_url = f"{self.links_url()}{body['id']}/"
        detail = self.client.get(detail_url)
        assert detail.status_code == 200 and detail.json() == body
        patched = self.client.patch(detail_url, {"weight": 80.5}, format="json")
        assert patched.status_code == 200, patched.content
        assert patched.json()["weight"] == 80.5
        assert self.client.put(detail_url, {"weight": 10}, format="json").status_code == 405

        duplicate = self.client.post(
            self.links_url(),
            {"competence_id": self.competence["id"], "weight": 10},
            format="json",
        )
        assert duplicate.status_code == 409

        assert self.client.delete(detail_url).status_code == 204
        assert not Relationship.objects.filter(pk=body["id"]).exists()
        assert self.client.get(detail_url).status_code == 404

    def test_link_validation_and_not_found(self):
        url = self.links_url()
        for bad_payload in (
            {"competence_id": self.competence["id"]},
            {"competence_id": self.competence["id"], "weight": "75"},
            {"competence_id": self.competence["id"], "weight": True},
            {"competence_id": self.competence["id"], "weight": None},
        ):
            response = self.client.post(url, bad_payload, format="json")
            assert response.status_code == 400, (bad_payload, response.content)
        assert self.client.post(
            url, {"weight": 10}, format="json"
        ).status_code == 400
        assert self.client.post(
            url, {"competence_id": "not-a-uuid", "weight": 10}, format="json"
        ).status_code == 400
        assert self.client.post(
            url,
            {"competence_id": "00000000-0000-0000-0000-000000000000", "weight": 10},
            format="json",
        ).status_code == 404

        created = self.client.post(
            url, {"competence_id": self.competence["id"], "weight": 75}, format="json"
        ).json()
        detail_url = f"{url}{created['id']}/"
        assert self.client.patch(detail_url, {}, format="json").status_code == 400
        assert self.client.patch(detail_url, {"weight": "x"}, format="json").status_code == 400
        assert self.client.patch(detail_url, {"weight": False}, format="json").status_code == 400
        assert self.client.get(f"{self.links_url(self.other_element['id'])}{created['id']}/").status_code == 404
        assert self.client.patch(
            f"{self.links_url(self.other_element['id'])}{created['id']}/",
            {"weight": 10},
            format="json",
        ).status_code == 404
        assert self.client.delete(
            f"{self.links_url(self.other_element['id'])}{created['id']}/"
        ).status_code == 404
        assert self.client.get(
            f"{url}00000000-0000-0000-0000-000000000000/"
        ).status_code == 404

        other_ontology = create_test_ontology("ApiLinksOther")
        other_element = create_test_element(other_ontology["id"], "topic", "OtherTopic", user_id=1)
        other_competence = create_test_competence(other_ontology["id"], "O-1")
        assert self.client.post(
            url, {"competence_id": other_competence["id"], "weight": 10}, format="json"
        ).status_code == 404
        assert self.client.post(
            self.links_url(other_element["id"]),
            {"competence_id": self.competence["id"], "weight": 10},
            format="json",
        ).status_code == 404

    def test_incompatible_or_missing_model_conflict(self):
        from at_ontology.apps.ontology.models import Ontology

        no_model = Ontology.objects.create(name="NoModelLinks")
        response = self.client.get(self.links_url(ontology_id=str(no_model.pk)))
        assert response.status_code == 409

    def test_schema_endpoints(self):
        assert self.client.get("/api/schema/").status_code == 200
        assert self.client.get("/api/swagger/").status_code == 200
        assert self.client.get("/api/redoc/").status_code == 200
