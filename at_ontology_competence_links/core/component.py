from at_queue.core.at_component import ATComponent
from at_queue.utils.decorators import component_method

from at_ontology_competence_links.apps.competence_links import service
from at_ontology_structure.apps.course_structure.auth import verify_token_with_component


class ATOntologyCompetenceLinks(ATComponent):
    async def _resolve_user_id(self, auth_token: str | None) -> int | None:
        if not auth_token:
            return None
        return await verify_token_with_component(self, auth_token)

    @component_method
    async def list_ontology_models(self, auth_token: str = None) -> list[dict]:
        await self._resolve_user_id(auth_token)
        return await service.list_models_data()

    @component_method
    async def list_ontologies(self, model_names: list[str] = None, auth_token: str = None) -> dict:
        user_id = await self._resolve_user_id(auth_token)
        return await service.list_ontologies_data(user_id, model_names=model_names)

    @component_method
    async def get_course_structure(self, ontology_id: str, auth_token: str = None) -> list[dict]:
        user_id = await self._resolve_user_id(auth_token)
        data = await service.get_course_structure(ontology_id, user_id)
        return data["tree"]

    @component_method
    async def get_competence_structure(
        self, ontology_id: str, auth_token: str = None
    ) -> list[dict]:
        user_id = await self._resolve_user_id(auth_token)
        data = await service.get_competence_structure(ontology_id, user_id)
        return data["tree"]

    @component_method
    async def get_competence_links(
        self,
        ontology_id: str,
        element_id: str = None,
        auth_token: str = None,
    ) -> list[dict]:
        user_id = await self._resolve_user_id(auth_token)
        if element_id is None:
            return await service.list_ontology_links(ontology_id, user_id)
        return await service.list_element_links(ontology_id, element_id, user_id)

    @component_method
    async def get_competence_link(
        self,
        ontology_id: str,
        element_id: str,
        link_id: str,
        auth_token: str = None,
    ) -> dict:
        user_id = await self._resolve_user_id(auth_token)
        return await service.get_link(ontology_id, element_id, link_id, user_id)

    @component_method
    async def create_competence_link(
        self,
        ontology_id: str,
        element_id: str,
        data: dict,
        auth_token: str = None,
    ) -> dict:
        user_id = await self._resolve_user_id(auth_token)
        return await service.create_link(ontology_id, element_id, data, user_id)

    @component_method
    async def update_competence_link(
        self,
        ontology_id: str,
        element_id: str,
        link_id: str,
        data: dict,
        auth_token: str = None,
    ) -> dict:
        user_id = await self._resolve_user_id(auth_token)
        return await service.update_link(ontology_id, element_id, link_id, data, user_id)

    @component_method
    async def delete_competence_link(
        self,
        ontology_id: str,
        element_id: str,
        link_id: str,
        auth_token: str = None,
    ) -> None:
        user_id = await self._resolve_user_id(auth_token)
        await service.delete_link(ontology_id, element_id, link_id, user_id)
