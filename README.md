# AT_ONTOLOGY_COMPETENCE_LINKS

Компонент выбора компетенций для элементов курса/дисциплины (F_kr, процедура из `docs/general/theory/spec.md`).

Типы элементов, компетенций и связи «компетенция → элемент» разрешаются с
учётом транзитивных импортов модели онтологии.

## Возможности

- Просмотр доступных онтологий (открытые и, при наличии токена, личные) с фильтром по моделям онтологий.
- Чтение структуры курса (`F_s`) и дерева компетенций (`F_k`) из общей онтологической БД.
- Назначение и редактирование связей «компетенция — элемент курса» с весом:
  - список всех связей онтологии и связей выбранного элемента;
  - создание связи (компетенция + вес);
  - изменение веса;
  - удаление связи.
- Хранение связей без изменения схемы БД: `Relationship` настроенного типа + числовое `RelationshipPropertyAssignment` (определяемое настройками совместимости).
- Поддержка вычисляемых (legacy) значений веса и устойчивость к некорректным/отсутствующим значениям.
- Настройки совместимости моделей онтологий (`OntologyModelSettings` из БД `structure` компонента `F_s`).
- HTTP API (`adrf` + `drf-spectacular`) и `at_queue`-компонент `ATOntologyCompetenceLinks`.
- Обучающие воздействия в текущую версию не входят и находятся в разработке (UI-заглушки нет).

## Требования

- Python 3.12, Poetry
- RabbitMQ и запущенный `at_queue`
- `AT_USER_NG` (`AuthWorker`) для авторизации
- Общая онтологическая БД (`ontology`)
- БД настроек совместимости `AT_ONTOLOGY_STRUCTURE` (`structure`, схема `course_structure` должна существовать — обычно её создаёт `F_s`)
- Установленный пакет `at-ontology-competencies` (F_k) — git-зависимость Poetry; используется `get_competence_structure` для чтения дерева компетенций
- PostgreSQL для production (SQLite для локальной разработки)

## Переменные окружения

Полный список и значения по умолчанию — в `.env.sample`.

| Переменная | Назначение | Значение по умолчанию |
|---|---|---|
| `DB_ENGINE` | Движок служебной БД Django (`default`) | `sqlite` |
| `DB_NAME` | Имя/путь служебной БД (`default`) | `at_ontology_competence_links.sqlite3` |
| `DB_USER`, `DB_PASS`, `DB_HOST`, `DB_PORT` | Доступ к PostgreSQL для `default` | `at_ontology_competence_links`, `postgres`, `5432` |
| `ONTOLOGY_DB_ENGINE` | Движок общей онтологической БД (`ontology`) | `sqlite` |
| `ONTOLOGY_DB_NAME` | Имя/путь общей онтологической БД | `at_ontology.sqlite3` |
| `ONTOLOGY_DB_USER`, `ONTOLOGY_DB_PASS`, `ONTOLOGY_DB_HOST`, `ONTOLOGY_DB_PORT` | Доступ к PostgreSQL для `ontology` | `at_ontology`, `postgres`, `5432` |
| `STRUCTURE_DB_ENGINE` | Движок БД настроек `F_s` (`structure`) | `sqlite` |
| `STRUCTURE_DB_NAME` | Имя/путь БД настроек `OntologyModelSettings` | `at_ontology_structure.sqlite3` |
| `STRUCTURE_DB_USER`, `STRUCTURE_DB_PASS`, `STRUCTURE_DB_HOST`, `STRUCTURE_DB_PORT` | Доступ к PostgreSQL для `structure` | `at_ontology_structure`, `postgres`, `5432` |
| `AT_ONTOLOGY_COMPETENCE_LINKS_HOST`, `AT_ONTOLOGY_COMPETENCE_LINKS_PORT` | Адрес HTTP-сервера | `localhost`, `8000` |
| `SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS`, `CORS_ALLOW_ALL_ORIGINS`, `CORS_ALLOWED_ORIGINS` | Настройки Django/CORS | см. `.env.sample` |
| `AT_ONTOLOGY_COMPETENCE_LINKS_DEFAULT_MODELS` | Имена моделей онтологий через запятую для фильтрации по умолчанию (пусто — все совместимые) | пусто |
| `RABBITMQ_URL`, `RABBITMQ_HOST`, `RABBITMQ_PORT`, `RABBITMQ_LOGIN`, `RABBITMQ_PASSWORD`, `RABBITMQ_VHOST`, `RABBITMQ_SSL` | Подключение к RabbitMQ / `at_queue` | `localhost`, `5672`, `guest`/`guest`, `/` |

Приоритет источников настроек: CLI-аргументы `python -m at_ontology_competence_links` > переменные окружения > `.env` > значения по умолчанию.

CLI-флаги: `--server-host`, `--server-port`, RabbitMQ `--url`, `--host`, `--port`, `--login`, `--password`, `--virtualhost`, `--ssl` (см. `core/arguments.py`).

## Стандартные модели и запуск

При старте `python -m at_ontology_competence_links` выполняются:
1. миграции `default` (`migrate --database=default`), `ontology` (`--database=ontology`) и настроек `course_structure` в `structure` (идемпотентно, как в `F_q`/`F_k`);
2. загрузка отсутствующих стандартных моделей онтологий (`normative-types`, `applied-course-discipline-types-v20_12_2026`) из пакета `at-ontology`;
3. создание суперпользователя Django по `DJANGO_SUPERUSER_*` (`createsuperuser --no-input`); если переменные не заданы — fallback-создание временного суперпользователя `admin` / `1=qpALzm` в служебной БД `default`, если его нет;
4. запуск ASGI-сервера с lifespan-компонентом `at_queue` `ATOntologyCompetenceLinks` (компонент кладётся в `scope["components"]`).

В production миграции общей `ontology`-БД и БД `structure` должны применяться контролируемо (например, однократно при развёртывании). Схема `course_structure` в `structure` обычно создаётся `F_s`. Пакет `at-ontology-competencies` подключается git-зависимостью Poetry (`at-ontology-competencies = {git = ..., rev = "master"}`); при локальной разработке для неполикейной ревизии допустима временная editable-установка без изменения `pyproject.toml`.

## Запуск и проверка

```bash
poetry install
cp .env.sample .env
poetry run python -m at_ontology_competence_links
poetry run python -m at_ontology_competence_links call_command <command> [args]   # Django management-команда без запуска сервера
poetry run python manage.py test
poetry run python manage.py check
poetry build
```

Текущий набор тестов: **41 тест** (чтение структуры/компетенций/онтологий, auth, сервис связей/весов/legacy/дублей/настроек/прав, API, `at_queue`-компонент). `pre-commit run --all-files` выполняется пользователем (git-операции — на его стороне).

## API

Префикс `/api/` (все UUID передаются строками; ошибки — стандартные DRF: 400/401/403/404/409/503).

### Чтение моделей, онтологий и структуры

- `GET /api/ontology-models/` — все модели онтологий с `id, name, label, description, compatible, errors`; `?compatible=true` — только совместимые.
- `GET /api/ontology-models/{id}/vertex-types/`, `/relationship-types/`, `/properties/?type_name=...` — варианты типов/свойств из БД (свойства с учётом наследования) для селектов настроек.
- `GET /api/ontologies/?models=<имя1>,<имя2>` — `{"public": [...], "personal": [...]}`; `personal` заполняется только при валидном токене; query `models` поддерживает запятые и повторяющиеся параметры; без параметра используются `AT_ONTOLOGY_COMPETENCE_LINKS_DEFAULT_MODELS`, а если пусто — все совместимые модели; неизвестное имя модели — 400.
- `GET /api/ontologies/{ontology_id}/` — детали онтологии.
- `GET /api/ontologies/{ontology_id}/tree/` — дерево курса `{"ontology": {...}, "tree": [...]}` (read-only, контракт `F_s`).
- `GET /api/ontologies/{ontology_id}/competencies/` — дерево компетенций `{"ontology": {...}, "tree": [...]}` (read-only, контракт `F_k`).
- `GET /api/ontologies/{ontology_id}/competence-links/` — все связи онтологии `[{"id", "element_id", "competence_id", "weight"}]` (для матрицы).

### Связи элемента курса

- `GET /api/ontologies/{ontology_id}/elements/{element_id}/competence-links/` — список связей выбранного элемента.
- `POST /api/ontologies/{ontology_id}/elements/{element_id}/competence-links/` — создать связь.
  Тело: `{"competence_id": "uuid", "weight": 75}`.
  Ответ `201`: `{"id": "uuid", "element_id": "uuid", "competence_id": "uuid", "weight": 75}`.
- `GET /api/ontologies/{ontology_id}/elements/{element_id}/competence-links/{link_id}/` — связь (404 если не принадлежит элементу/онтологии/типу).
- `PATCH /api/ontologies/{ontology_id}/elements/{element_id}/competence-links/{link_id}/` — изменение веса: `{"weight": 80}` → `200` объект связи. `PUT` не поддерживается (405).
- `DELETE /api/ontologies/{ontology_id}/elements/{element_id}/competence-links/{link_id}/` — удалить связь (каскадно удаляются её `RelationshipPropertyAssignment`) → `204`.

Ошибки: некорректный/отсутствующий/нечисловой/`bool`/не конечный вес → `400` с ошибкой поля `weight`; повторная связь для пары (элемент, компетенция) → `409`; элемент не из этой онтологии/не курсовой тип, компетенция не из этой онтологии/не тип компетенции, связь от другого элемента или несуществующая → `404`; модель несовместима/отсутствует или в ней нет настроенных типа связи/свойства веса → `409`.

### Настройки совместимости моделей

- `GET/POST /api/ontology-model-settings/`, `GET/PATCH/DELETE /api/ontology-model-settings/{id}/` — `OntologyModelSettings` из БД `structure` (чтение открыто; мутации только суперпользователю: без токена 401, не-суперпользователь 403).
- `GET /api/ontology-model-settings/defaults/` — значения по умолчанию для всех полей.
- `/api/schema/`, `/api/swagger/`, `/api/redoc/` — OpenAPI/Swagger/Redoc.

## Формат связи, веса и правила

- Связь — `Relationship` в общей БД `ontology`:
  - тип — `settings["competence_to_element_relationship_type_name"]` (по умолчанию `CourceDiscipline.relationship_types.CompetenceToElement`);
  - `source` — вершина-компетенция (`settings["competence_type_name"]`), `target` — вершина элемента курса (один из четырёх типов элементов из `OntologyModelSettings`);
  - `name` генерируется как `competence_link_<8 hex>` (уникально в онтологии).
- Вес — `RelationshipPropertyAssignment` со значением-числом (скаляр `int`/`float`) для определения `RelationshipTypePropertyDefinition` с именем `settings["competence_to_element_weight_field_name"]` (по умолчанию `weight`), найденного по цепочке `derived_from` от типа связи.
- Валидация веса: конечное число (`int`/`float`, не `bool`), диапазон не ограничивается схемой. При чтении поддерживается legacy-словарь `{"<weight_field>": число}`, отсутствие/невалидное значение → `weight: null`.
- Одна связь на пару `(элемент, компетенция)`: повторное создание → 409. Legacy-дубли при чтении дедуплицируются детерминированно (первая по `id`); порядок списков связей — по `id`.
- При `PATCH` обновляется первая существующая assignment веса (по `id`) или создаётся при её отсутствии (legacy-связь без веса).
- При ошибке создания assignment только что созданная `Relationship` удаляется (компенсация).

## `at_queue`-компонент `ATOntologyCompetenceLinks`

Методы компонента (async, при переданном `auth_token` проверяют его через `AuthWorker.verify_token`; права/ошибки как в HTTP API):
- `list_ontology_models(auth_token=None) -> list[dict]`
- `list_ontologies(model_names=None, auth_token=None) -> dict`
- `get_course_structure(ontology_id, auth_token=None) -> list[dict]` (корни дерева курса)
- `get_competence_structure(ontology_id, auth_token=None) -> list[dict]` (корни дерева компетенций)
- `get_competence_links(ontology_id, element_id=None, auth_token=None) -> list[dict]` (все связи онтологии или связи выбранного элемента)
- `get_competence_link(ontology_id, element_id, link_id, auth_token=None) -> dict`
- `create_competence_link(ontology_id, element_id, data, auth_token=None) -> dict`
- `update_competence_link(ontology_id, element_id, link_id, data, auth_token=None) -> dict`
- `delete_competence_link(ontology_id, element_id, link_id, auth_token=None) -> None`

## Авторизация и права

Заголовок `Authorization: Token <token>`; токен проверяется через `AuthWorker.verify_token` / `me` (`AT_USER_NG`) по `at_queue`.

- Открытые онтологии (`user_id IS NULL`): чтение (дерево курса/компетенции/связи) и CRUD связей доступны всем, в том числе без токена.
- Личные онтологии (`user_id IS NOT NULL`):
  - чтение — только владельцу с валидным токеном (аноним/другой пользователь → 404);
  - запись (POST/PATCH/DELETE связи) — только владельцу: аноним → 401, другой пользователь → 404.
- Невалидный токен → 401; недоступность `AuthWorker` → 503; без токена — аноним.
- Настройки совместимости: чтение открыто, мутации только суперпользователю.

## Примечание

Обучающие воздействия в текущую версию не входят и находятся в разработке (UI-заглушки нет).
