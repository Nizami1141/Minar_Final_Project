# MinaR — распределение работы и план коммитов

Роли взяты из Project Proposal. Каждый работает в своей зоне файлов, поэтому конфликтов при merge почти не будет.
Каждая задача — отдельный коммит (а лучше отдельная ветка + Pull Request), так что у каждого участника получается 8–10 коммитов.

| Участник | Зона ответственности (из proposal) | Основные файлы |
| --- | --- | --- |
| **Elvin Azizli** | Архитектура, FastAPI backend, интеграция спутниковых API | `backend/api/`, `backend/services/analysis_service.py`, `summarizers.py`, `output_validator.py`, `backend/domain.py`, `backend/eval/`, `src/app/api/*` |
| **Ramil Khaspoladov** | UI-компоненты, стили слоёв карты, работа с данными на клиенте | `src/components/`, `src/app/*/page.jsx`, `src/app/globals.css`, `src/lib/` |
| **Nizami Guliyev** | PostgreSQL/PostGIS, логирование, Telegram-бот, Docker | `backend/db/`, `backend/services/repository.py`, `alerting.py`, `metrics.py`, `telegram_notifier.py`, `backend/api/monitoring_routes.py`, `backend/watchdog.py`, `backend/logging_config.py`, `Dockerfile`, `docker-compose.yml` |

## Как коммитить (для всех)

Каждый коммитит **со своего компьютера и своего GitHub-аккаунта**, чтобы в истории был виден реальный автор.

```powershell
git config --global user.name "Имя Фамилия"
git config --global user.email "почта@от.github"
```

Порядок работы над одной задачей:

```powershell
git checkout main
git pull
git checkout -b feature/<короткое-имя-задачи>
# ... работа ...
git add <файлы>
git commit -m "feat(api): add priority ranking endpoint"
git push -u origin feature/<короткое-имя-задачи>
```

Потом открыть Pull Request на GitHub, второй участник смотрит и делает merge.
Формат сообщения: `тип(область): что сделано` — типы `feat`, `fix`, `chore`, `docs`, `test`, `refactor`.
Никогда не коммитить `.env`, `.env.local`, ключи и токены — только `.env.example` с пустыми значениями.

Запуск всего проекта для проверки своей задачи: `docker compose up --build` (см. README).

---

## Шаг 0. Импорт уже готового кода (у каждого свой PR)

Готовый код разложен по участникам; точные файлы и коммиты — в папке `handoff/` у Nizami (`handoff/START-HERE.md`).

| Порядок | Кто | Ветка | Коммитов |
| --- | --- | --- | --- |
| 1 | Nizami | `feature/database` — схема PostGIS, демо-база, доступ к данным | 2 |
| 2 | Elvin | `feature/ai-analysis` — AI-сводка риска, `POST /api/analyze`, тесты, оценка | 5 |
| 2 | Ramil | `feature/area-analysis-ui` — панель анализа, рисование области на карте, чистка скриптов | 3 |
| 3 | Nizami | `feature/monitoring-docker` — логи, Telegram-алерты, watchdog, Docker (после merge PR Эльвина) | 5 |

Новые задачи ниже начинаются после шага 0.

## Nizami Guliyev — БД, логирование, Telegram, Docker

Дальше (по желанию):

1. `feat(db): index + query for alert history by period` — если Ramil захочет фильтр по датам на странице мониторинга.
2. `chore(db): backup script` — `pg_dump` из контейнера в `backend/db/backups/` (папку добавить в `.gitignore`).

## Elvin Azizli — backend API и спутниковые данные

| # | Коммит | Что сделать | Зависит от |
| --- | --- | --- | --- |
| E1 | `feat(api): GET /api/priority ranking endpoint (FR-05)` | В `repository.py` метод `priority_ranking(limit)` — `SELECT ... FROM v_priority_ranking ORDER BY priority_rank LIMIT %s`; новый файл `backend/api/priority_routes.py`, подключить в `main.py`. | — |
| E2 | `feat(api): clearance progress endpoints (FR-07)` | `GET /api/clearance/progress` (view `v_district_progress`) и `POST /api/clearance/records` (запись в `clearance_records`, проверка `cleared_area_km2 > 0`). | — |
| E3 | `feat(satellite): bbox parameter and Sentinel latency reporting` | `src/app/api/satellite/route.js`: брать bbox из query (`?bbox=w,s,e,n`) вместо захардкоженного Fuzuli; замерять время ответа Copernicus и отправлять `POST ${BACKEND_URL}/api/monitoring/samples` с `{"metric":"sentinel_response_ms","value":<мс>}` — тогда сработает алерт «Satellite imagery feed is slow». | API мониторинга (уже есть) |
| E4 | `fix(security): move weather API calls to a server route (FR-04)` | В `src/app/dashboard/page.jsx` ключ OpenWeather **захардкожен в коде** — перенести вызовы в `src/app/api/weather/route.js`, ключ в `OPENWEATHER_API_KEY` (`.env.example`, `docker-compose.yml` → сервис `web`). Старый ключ перевыпустить. | — |
| E5 | `test(api): endpoint tests for priority and clearance` | `backend/tests/test_api_endpoints.py` через `fastapi.testclient.TestClient` и фейковый репозиторий (как в `test_ai_analysis.py`). | E1, E2 |
| E6 | `chore(backend): remove or document prototype ai/vision routes` | `api/ai_routes.py`, `api/vision_routes.py`, `services/llm_agent.py`, `services/vision_model.py` возвращают заглушки — удалить или явно пометить в README. | — |

## Ramil Khaspoladov — UI и карта

| # | Коммит | Что сделать | Зависит от |
| --- | --- | --- | --- |
| R2 | `feat(ui): system status page for monitoring alerts` | Новая страница `src/app/monitoring/page.jsx` + прокси `src/app/api/monitoring/route.js` (как `api/analyze/route.js`) к `GET /api/monitoring/status` и `/api/monitoring/alerts`. Таблица алертов: severity (цвет), сообщение, время, доставлено ли в Telegram, resolved. Ссылка в `Sidebar.jsx`. | API мониторинга (уже есть) |
| R3 | `feat(clearance): load progress from the database instead of mock data` | `src/app/clearance/page.jsx` берёт данные из `/api/clearance/progress`; состояния загрузки и ошибки. | E2 |
| R4 | `feat(dashboard): priority ranking panel` | Панель «Top-10 зон для обследования» из `/api/priority`; клик по зоне — карта перелетает к ней. | E1 |
| R5 | `feat(dashboard): weather card via server route` | Погодная карточка использует `/api/weather` из E4. | E4 |
| R6 | `feat(map): risk legend and loading states` | Легенда цветов риска (`RISK_COLORS` из `AreaAnalysisPanel.jsx`) на карте, скелетоны при загрузке. | — |

## Порядок, чтобы никто не ждал

1. После шага 0, параллельно: Elvin E1, E2, E4, E6 · Ramil R2, R6.
2. Затем: Elvin E3, E5 · Ramil R3 (после E2), R4 (после E1), R5 (после E4).
3. Перед сдачей: каждый запускает `docker compose up --build` и проверяет свою часть; Nizami прогоняет `pytest`.
