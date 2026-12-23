from unittest.mock import AsyncMock
from unittest.mock import patch

from asgiref.sync import async_to_sync
from django.test import TestCase
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.test import APIClient

from at_ontology_competence_links.apps.competence_links import service
from at_ontology_competence_links.apps.competence_links.tests.helpers import auth_as
from at_ontology_competence_links.apps.competence_links.tests.helpers import create_test_competence
from at_ontology_competence_links.apps.competence_links.tests.helpers import create_test_element
from at_ontology_competence_links.apps.competence_links.tests.helpers import create_test_ontology
from at_ontology_competence_links.apps.competence_links.tests.helpers import load_test_models
from at_ontology_structure.apps.course_structure.exceptions import ServiceUnavailable


class CompetenceLinksAPIAuthTest(TestCase):
    databases = {"default", "ontology", "structure"}

    @classmethod
    def setUpTestData(cls):
        cls.model = load_test_models()

    def setUp(self):
        self.client = APIClient()
        self.public = create_test_ontology("AuthLinksPublic")
        self.public_element = create_test_element(self.public["id"], "topic", "PublicTopic", user_id=1)
        self.public_competence = create_test_competence(self.public["id"], "A-1")
        self.personal = create_test_ontology("AuthLinksPersonal", user_id=42, is_public=False)
        self.personal_element = create_test_element(
            self.personal["id"], "topic", "PersonalTopic", user_id=42
        )
        self.personal_competence = create_test_competence(
            self.personal["id"], "P-1", user_id=42
        )
        self.personal_competence_2 = create_test_competence(
            self.personal["id"], "P-2", user_id=42
        )
        self.personal_link = async_to_sync(service.create_link)(
            self.personal["id"],
            self.personal_element["id"],
            {"competence_id": self.personal_competence["id"], "weight": 75},
            42,
        )

    def test_invalid_token_401_and_unavailable_503(self):
        with patch(
            "at_ontology_competence_links.apps.competence_links.auth.get_component_from_request",
            return_value=object(),
        ), patch(
            "at_ontology_competence_links.apps.competence_links.auth.verify_token_with_component",
            new=AsyncMock(side_effect=AuthenticationFailed("bad")),
        ):
            response = self.client.get("/api/ontologies/", HTTP_AUTHORIZATION="Token bad")
        assert response.status_code == 401
        with patch(
            "at_ontology_competence_links.apps.competence_links.auth.get_component_from_request",
            return_value=object(),
        ), patch(
            "at_ontology_competence_links.apps.competence_links.auth.verify_token_with_component",
            new=AsyncMock(side_effect=ServiceUnavailable("down")),
        ):
            response = self.client.get("/api/ontologies/", HTTP_AUTHORIZATION="Token tok")
        assert response.status_code == 503

    def test_personal_ontology_access_matrix(self):
        base = (
            f"/api/ontologies/{self.personal['id']}/elements/"
            f"{self.personal_element['id']}/competence-links/"
        )
        detail = f"{base}{self.personal_link['id']}/"
        payload = {"competence_id": self.personal_competence["id"], "weight": 10}
        assert self.client.get(base).status_code == 404
        assert self.client.get(detail).status_code == 404
        assert self.client.post(base, payload, format="json").status_code == 401
        assert self.client.patch(detail, {"weight": 80}, format="json").status_code == 401
        assert self.client.delete(detail).status_code == 401
        with auth_as(7):
            assert self.client.get(base, HTTP_AUTHORIZATION="Token tok").status_code == 404
            assert self.client.get(detail, HTTP_AUTHORIZATION="Token tok").status_code == 404
            assert (
                self.client.post(base, payload, format="json", HTTP_AUTHORIZATION="Token tok").status_code
                == 404
            )
            assert (
                self.client.patch(
                    detail, {"weight": 80}, format="json", HTTP_AUTHORIZATION="Token tok"
                ).status_code
                == 404
            )
            assert self.client.delete(detail, HTTP_AUTHORIZATION="Token tok").status_code == 404
            assert (
                self.client.get(
                    f"/api/ontologies/{self.personal['id']}/tree/",
                    HTTP_AUTHORIZATION="Token tok",
                ).status_code
                == 404
            )
        with auth_as(42):
            assert self.client.get(base, HTTP_AUTHORIZATION="Token tok").status_code == 200
            assert self.client.get(detail, HTTP_AUTHORIZATION="Token tok").status_code == 200
            response = self.client.post(
                base,
                {"competence_id": self.personal_competence_2["id"], "weight": 10},
                format="json",
                HTTP_AUTHORIZATION="Token tok",
            )
            assert response.status_code == 201
            new_detail = f"{base}{response.json()['id']}/"
            assert (
                self.client.patch(
                    new_detail, {"weight": 90}, format="json", HTTP_AUTHORIZATION="Token tok"
                ).status_code
                == 200
            )
            assert self.client.delete(new_detail, HTTP_AUTHORIZATION="Token tok").status_code == 204

    def test_public_ontology_accessible_anonymously(self):
        base = (
            f"/api/ontologies/{self.public['id']}/elements/"
            f"{self.public_element['id']}/competence-links/"
        )
        response = self.client.post(
            base, {"competence_id": self.public_competence["id"], "weight": 75}, format="json"
        )
        assert response.status_code == 201
        created = response.json()
        detail = f"{base}{created['id']}/"
        assert self.client.patch(detail, {"weight": 80}, format="json").status_code == 200
        assert self.client.delete(detail).status_code == 204
