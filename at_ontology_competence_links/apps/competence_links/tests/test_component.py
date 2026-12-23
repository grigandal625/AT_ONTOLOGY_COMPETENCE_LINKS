import asyncio
from unittest.mock import AsyncMock
from unittest.mock import patch

from asgiref.sync import async_to_sync
from at_queue.core.session import ConnectionParameters
from django.test import TransactionTestCase
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.exceptions import NotAuthenticated
from rest_framework.exceptions import NotFound

from at_ontology_competence_links.apps.competence_links import service
from at_ontology_competence_links.apps.competence_links.tests.helpers import create_test_competence
from at_ontology_competence_links.apps.competence_links.tests.helpers import create_test_element
from at_ontology_competence_links.apps.competence_links.tests.helpers import create_test_ontology
from at_ontology_competence_links.apps.competence_links.tests.helpers import load_test_models
from at_ontology_competence_links.core.component import ATOntologyCompetenceLinks
from at_ontology_structure.apps.course_structure.exceptions import ServiceUnavailable


class ComponentMethodsTest(TransactionTestCase):
    databases = {"default", "ontology", "structure"}

    def setUp(self):
        self.model = load_test_models()

    def _run(self, coro_fn):
        async def runner():
            component = ATOntologyCompetenceLinks(ConnectionParameters())
            return await coro_fn(component)

        return asyncio.run(runner())

    def test_public_methods_without_token(self):
        async def scenario(component):
            models = await component.list_ontology_models()
            assert any(
                model["name"] == "applied-course-discipline-types-v20_12_2026" for model in models
            )
            result = await component.list_ontologies(
                model_names=["applied-course-discipline-types-v20_12_2026"]
            )
            assert result == {"public": [], "personal": []}

        self._run(scenario)

    def test_links_flow_and_structure_methods(self):
        ontology = create_test_ontology("CompLinksPublic")
        element = create_test_element(ontology["id"], "topic", "Topic", user_id=1)
        first_competence = create_test_competence(ontology["id"], "A-1")
        second_competence = create_test_competence(ontology["id"], "B-2")

        async def scenario(component):
            course = await component.get_course_structure(ontology["id"])
            assert course[0]["label"] == "Topic"
            competencies = await component.get_competence_structure(ontology["id"])
            assert {node["code"] for node in competencies} == {"A-1", "B-2"}

            first = await component.create_competence_link(
                ontology["id"],
                element["id"],
                {"competence_id": first_competence["id"], "weight": 75},
            )
            assert first["weight"] == 75
            second = await component.create_competence_link(
                ontology["id"],
                element["id"],
                {"competence_id": second_competence["id"], "weight": 80.5},
            )
            listed = await component.get_competence_links(ontology["id"], element["id"])
            assert [item["id"] for item in listed] == sorted([first["id"], second["id"]])
            all_links = await component.get_competence_links(ontology["id"])
            assert [item["id"] for item in all_links] == sorted([first["id"], second["id"]])
            got = await component.get_competence_link(ontology["id"], element["id"], first["id"])
            assert got["weight"] == 75
            updated = await component.update_competence_link(
                ontology["id"], element["id"], first["id"], {"weight": 90}
            )
            assert updated["weight"] == 90
            await component.delete_competence_link(ontology["id"], element["id"], second["id"])
            remaining = await component.get_competence_links(ontology["id"], element["id"])
            assert [item["id"] for item in remaining] == [first["id"]]

        self._run(scenario)

    def test_token_is_verified_and_used_for_personal_access(self):
        personal = create_test_ontology("CompLinksPersonal", user_id=42, is_public=False)
        element = create_test_element(personal["id"], "topic", "Topic", user_id=42)
        competence = create_test_competence(personal["id"], "P-1", user_id=42)
        competence2 = create_test_competence(personal["id"], "P-2", user_id=42)
        link = async_to_sync(service.create_link)(
            personal["id"],
            element["id"],
            {"competence_id": competence["id"], "weight": 75},
            42,
        )

        async def scenario(component):
            with patch.object(
                component, "check_external_registered", new=AsyncMock(return_value=True)
            ), patch.object(
                component, "exec_external_method", new=AsyncMock(return_value=42)
            ) as exec_mock:
                result = await component.list_ontologies(auth_token="tok")
                assert [item["id"] for item in result["personal"]] == [personal["id"]]
                course = await component.get_course_structure(personal["id"], auth_token="tok")
                assert course[0]["label"] == "Topic"
                competencies = await component.get_competence_structure(
                    personal["id"], auth_token="tok"
                )
                assert {node["code"] for node in competencies} == {"P-1", "P-2"}
                links = await component.get_competence_links(
                    personal["id"], element["id"], auth_token="tok"
                )
                assert [item["id"] for item in links] == [link["id"]]
                got = await component.get_competence_link(
                    personal["id"], element["id"], link["id"], auth_token="tok"
                )
                assert got["weight"] == 75
                created = await component.create_competence_link(
                    personal["id"],
                    element["id"],
                    {"competence_id": competence2["id"], "weight": 10},
                    auth_token="tok",
                )
                assert created["weight"] == 10
                await component.update_competence_link(
                    personal["id"],
                    element["id"],
                    created["id"],
                    {"weight": 20},
                    auth_token="tok",
                )
                await component.delete_competence_link(
                    personal["id"], element["id"], created["id"], auth_token="tok"
                )
                verify_calls = [
                    call
                    for call in exec_mock.await_args_list
                    if call.kwargs.get("methode_name") == "verify_token"
                ]
                assert verify_calls and verify_calls[0].kwargs == {
                    "reciever": "AuthWorker",
                    "methode_name": "verify_token",
                    "method_args": {"token": "tok"},
                }

        self._run(scenario)

    def test_personal_access_failures(self):
        personal = create_test_ontology("CompLinksSecret", user_id=42, is_public=False)
        element = create_test_element(personal["id"], "topic", "Topic", user_id=42)
        competence = create_test_competence(personal["id"], "P-1", user_id=42)
        link = async_to_sync(service.create_link)(
            personal["id"],
            element["id"],
            {"competence_id": competence["id"], "weight": 75},
            42,
        )

        async def scenario(component):
            with self.assertRaises(NotFound):
                await component.get_competence_links(personal["id"], element["id"])
            with self.assertRaises(NotFound):
                await component.get_competence_links(personal["id"])
            with self.assertRaises(NotFound):
                await component.get_competence_link(personal["id"], element["id"], link["id"])
            with self.assertRaises(NotFound):
                await component.get_course_structure(personal["id"])
            with self.assertRaises(NotFound):
                await component.get_competence_structure(personal["id"])
            with self.assertRaises(NotAuthenticated):
                await component.create_competence_link(
                    personal["id"],
                    element["id"],
                    {"competence_id": competence["id"], "weight": 10},
                )
            with self.assertRaises(NotAuthenticated):
                await component.update_competence_link(
                    personal["id"], element["id"], link["id"], {"weight": 10}
                )
            with self.assertRaises(NotAuthenticated):
                await component.delete_competence_link(personal["id"], element["id"], link["id"])
            with patch.object(
                component, "check_external_registered", new=AsyncMock(return_value=True)
            ), patch.object(
                component, "exec_external_method", new=AsyncMock(return_value=7)
            ):
                with self.assertRaises(NotFound):
                    await component.get_competence_links(
                        personal["id"], element["id"], auth_token="tok7"
                    )

        self._run(scenario)

    def test_invalid_token_and_unavailable_auth_worker(self):
        async def scenario(component):
            with patch.object(
                component, "check_external_registered", new=AsyncMock(return_value=True)
            ), patch.object(
                component,
                "exec_external_method",
                new=AsyncMock(side_effect=Exception("Invalid token")),
            ):
                with self.assertRaises(AuthenticationFailed):
                    await component.list_ontologies(auth_token="bad")
                with self.assertRaises(AuthenticationFailed):
                    await component.list_ontology_models(auth_token="bad")
            with patch.object(
                component, "check_external_registered", new=AsyncMock(return_value=False)
            ):
                with self.assertRaises(ServiceUnavailable):
                    await component.list_ontologies(auth_token="tok")

        self._run(scenario)
