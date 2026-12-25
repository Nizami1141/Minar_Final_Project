# Nano Banana prompts for the MinaR presentation diagrams

How to use:
1. Use **Nano Banana Pro** if you have it. It renders small text far better than the base model.
2. Send **one prompt per image**, each in a new chat. Paste the STYLE block first, then the diagram prompt.
3. If a label comes out misspelled, reply: *"Keep everything identical, only fix the text '<wrong>' to '<right>'."* Do not regenerate from scratch.
4. Check each image against `backend/db/schema.sql` before putting it on a slide. The grader asks about the design, so every name on the slide must exist in the project.

---

## STYLE block (paste before every prompt)

```
Create a clean, professional software-engineering diagram for a university presentation slide.
Format: 16:9 landscape, 1920x1080, pure white background, flat vector style, no shadows, no 3D, no gradients, no icons, no people, no decorative art.
Font: one clean sans-serif (like Inter or Arial), dark grey #1F2937 text, minimum 14 px so it stays readable on a projector.
Accent colour: teal #2E8B9A for headers and arrows; light teal #E6F4F6 fill for boxes; red #DC2626 only for error/alternate paths.
Use standard UML notation exactly. Spell every label EXACTLY as written below, character by character. Do not add, translate, shorten or invent any text, class, attribute, method or arrow that is not listed.
```

---

## 1. ER diagram — database (slide: Database / Working System)

```
Draw an Entity-Relationship diagram (crow's foot notation) titled "MinaR — PostgreSQL + PostGIS schema".
Each table is a box with the table name in a teal header and one row per column. Mark primary keys with "PK" and foreign keys with "FK" on the left of the column.

Tables and columns:
users: PK user_id, full_name, email (unique), password_hash, role, is_active, created_at
districts: PK district_id, name (unique), iso_code, contaminated_area_km2, total_villages, boundary : MultiPolygon
hazard_zones: PK zone_id, FK district_id, name, risk_level, risk_score, status, source, geom : Polygon, created_at
strategic_assets: PK asset_id, name, asset_type, importance, geom : LineString
environmental_profiles: PK FK district_id, soil_type, soil_moisture_pct, geography, elevation_min_m, elevation_max_m, uxo_density_per_km2
clearance_records: PK record_id, FK district_id, FK zone_id, FK recorded_by, record_date, cleared_area_km2, devices_neutralized, notes
casualty_reports: PK report_id, FK district_id, period_start, period_end, injured, killed
ai_analyses: PK analysis_id, FK requested_by, FK district_id, area : Polygon, model_name, prompt_version, status, risk_level, summary, validation_errors, latency_ms, created_at
ai_detections: PK detection_id, FK analysis_id, hazard_type, confidence, location : Point, review_status, reviewer_note
alert_rules: PK rule_id, metric_name (unique), category, comparison, threshold, unit, window_seconds, severity, reason, response_steps
alert_events: PK event_id, FK rule_id, metric_value, message, fired_at, telegram_delivered, resolved_at

Relationships (crow's foot, one-to-many unless stated):
districts 1 — 0..* hazard_zones
districts 1 — 0..1 environmental_profiles
districts 1 — 0..* clearance_records
districts 1 — 0..* casualty_reports
districts 1 — 0..* ai_analyses
hazard_zones 1 — 0..* clearance_records
users 1 — 0..* clearance_records (label "recorded_by")
users 1 — 0..* ai_analyses (label "requested_by")
ai_analyses 1 — 0..* ai_detections
alert_rules 1 — 0..* alert_events
strategic_assets has no foreign key; draw it on the side with a dashed line to hazard_zones labelled "ST_DWithin 3 km (priority view)".

Layout: districts in the centre; geography tables (hazard_zones, strategic_assets, environmental_profiles) on the left; users, clearance_records, casualty_reports at the bottom; ai_analyses and ai_detections on the right; alert_rules and alert_events in a separate group at the top right labelled "Monitoring". Avoid crossing lines.
Small footer text: "Constraints: CHECK on enums and ranges, NOT NULL, UNIQUE, GiST spatial indexes".
```

---

## 2a. UML class diagram — domain model (slide: Class Diagram)

```
Draw a UML class diagram titled "MinaR — Domain model".
Each class is a 3-compartment box: class name (bold, teal header) / attributes / public methods. Prefix public members with "+" and private with "-". Show types after a colon.

Classes:
User: - userId: int, - email: str, - role: Role | + hasRole(role: Role): bool
District: - districtId: int, - name: str, - boundary: MultiPolygon | + clearedPercent(): float, + remainingKm2(): float
HazardZone: - zoneId: int, - riskLevel: RiskLevel, - riskScore: float, - status: ZoneStatus, - geom: Polygon | + markCleared(): void, + intersects(area: Polygon): bool
StrategicAsset: - name: str, - importance: int, - geom: LineString | + distanceTo(zone: HazardZone): float
EnvironmentalProfile: - soilType: str, - elevationRange: tuple, - uxoDensity: float | + riskHint(): RiskLevel
ClearanceRecord: - recordDate: date, - clearedAreaKm2: float, - devicesNeutralized: int | + validate(): void
AIAnalysis: - area: Polygon, - status: AnalysisStatus, - riskLevel: RiskLevel, - summary: str, - latencyMs: int | + isFallback(): bool
AIDetection: - hazardType: str, - confidence: float, - reviewStatus: ReviewStatus | + verify(): void, + rejectAsFalsePositive(): void
AlertRule: - metricName: str, - category: str, - threshold: float, - windowSeconds: int | + isBreached(value: float): bool, + formatMessage(value: float): str
AlertEvent: - metricValue: float, - firedAt: datetime, - telegramDelivered: bool | + resolve(): void

Enumerations (small boxes with «enumeration» stereotype):
Role: ADMIN, ANALYST, OPERATOR, VIEWER
RiskLevel: LOW, MEDIUM, HIGH, CRITICAL
AnalysisStatus: OK, FALLBACK, REJECTED, ERROR

Relationships with multiplicities:
District 1 ◆—— 0..* HazardZone (composition)
District 1 ◆—— 0..1 EnvironmentalProfile (composition)
District 1 —— 0..* ClearanceRecord (association)
User 1 —— 0..* ClearanceRecord (association, label "records")
User 1 —— 0..* AIAnalysis (association, label "requests")
AIAnalysis 1 ◆—— 0..* AIDetection (composition)
AlertRule 1 —— 0..* AlertEvent (association, label "fires")
HazardZone ..> StrategicAsset (dependency, dashed, label "near")
```

## 2b. UML class diagram — services (slide: Class Diagram, SOLID)

The AI part (AnalysisService, summarizers, OutputValidator, repository) matches `backend/services/`. Classes marked «planned» are not written yet: implement them or remove them from the prompt before the presentation.

```
Draw a UML class diagram titled "MinaR — Service layer (FastAPI backend)".
Use 3-compartment boxes; interfaces get the «interface» stereotype and italic names; realization arrows are dashed with a hollow triangle; dependency arrows are dashed with an open arrowhead.

Interfaces:
«interface» RiskSummarizer: + summarize(facts: AreaFacts): str | Summary
«interface» ImageryProvider: + fetchImage(bbox: BBox, layer: str, date: date): bytes
«interface» WeatherProvider: + current(lat: float, lng: float): Weather
«interface» Notifier: + send(message: str): bool
«interface» HazardRepository: + area_facts(bbox: BBox): AreaFacts, + save_analysis(...): int

Implementations (realization arrows to their interface):
GeminiSummarizer: - model: str, - client: genai.Client | + summarize(facts): str   → realizes RiskSummarizer
RuleBasedSummarizer: + summarize(facts): Summary   → realizes RiskSummarizer
CopernicusClient «planned»: - clientId: str | + fetchImage(bbox, layer, date): bytes   → realizes ImageryProvider
OpenMeteoProvider «planned»: + current(lat, lng): Weather   → realizes WeatherProvider
TelegramNotifier «planned»: - botToken: str, - chatId: str | + send(message): bool   → realizes Notifier
PostgisHazardRepository: - params: dict | + area_facts(bbox), + save_analysis(...), + ping(): bool   → realizes HazardRepository

Services:
AnalysisService: - repo: HazardRepository, - primary: RiskSummarizer, - fallback: RiskSummarizer, - validator: OutputValidator | + analyze_area(bbox: BBox): AnalysisResult
OutputValidator: + validate(raw: str, facts: AreaFacts, baseline: RiskLevel): Summary
PriorityService «planned»: - repo: HazardRepository | + topZones(limit: int): list[RankedZone]
MonitoringService «planned»: - rules: list[AlertRule], - notifier: Notifier | + record(metric: str, value: float): void, + evaluate(): list[AlertEvent]

Dependencies (dashed arrows): AnalysisService → HazardRepository, AnalysisService → RiskSummarizer (label "primary / fallback"), AnalysisService → OutputValidator, PriorityService → HazardRepository, MonitoringService → Notifier.
Draw every class marked «planned» with a dashed grey border so it is clearly not implemented yet.

Layout: services in the top row, interfaces in the middle row, implementations in the bottom row, so every arrow points downward.
```

**SOLID talking points for the slide (from this design):**
- **S** — `OutputValidator` only checks AI output; `AnalysisService` only orchestrates; `TelegramNotifier` only sends messages.
- **O** — a new model (e.g. OpenAI) is a new `RiskSummarizer` class; `AnalysisService` does not change.
- **L** — `RuleBasedSummarizer` can replace `GeminiSummarizer` anywhere; that is exactly how the fallback works.
- **I** — small interfaces (`Notifier` has one method); weather code does not depend on imagery code.
- **D** — services depend on `HazardRepository` / `RiskSummarizer` interfaces, not on PostGIS or Gemini directly; tests inject fakes.

---

## 3. Sequence diagrams (3 major use cases, no sign-in)

Use the same STYLE block. Each prompt is one image.

### 3.1 UC-1 Analyze a drawn area with AI risk summary

```
Draw a UML sequence diagram titled "UC-1: Analyze a drawn area (AI risk summary)".
Lifelines from left to right (actor stick figure first, then boxes with dashed vertical lines and activation bars):
GIS Analyst (actor), Map UI (Next.js), FastAPI /api/analyze, AnalysisService, HazardRepository (PostGIS), GeminiSummarizer, OutputValidator, RuleBasedSummarizer.

Messages in order (solid arrow = call, dashed arrow = return):
1. GIS Analyst → Map UI: draw rectangle on map
2. Map UI → FastAPI /api/analyze: POST {bbox}
3. FastAPI /api/analyze → FastAPI /api/analyze: validate bbox (self-call)
4. FastAPI /api/analyze → AnalysisService: analyze_area(bbox)
5. AnalysisService → HazardRepository (PostGIS): area_facts(bbox)
6. HazardRepository (PostGIS) --> AnalysisService: zones, soil, UXO density
7. AnalysisService → GeminiSummarizer: summarize(facts)
8. GeminiSummarizer --> AnalysisService: JSON {risk_level, summary}
9. AnalysisService → OutputValidator: validate(raw, facts, baseline)

Then an "alt" combined fragment (rectangle with label "alt" in the top-left corner) with three operands separated by dashed horizontal lines:
[output valid]
  10. OutputValidator --> AnalysisService: Summary
  11. AnalysisService → HazardRepository (PostGIS): save analysis (status = ok)
[invalid JSON or timeout > 30 s]   (draw these arrows in red)
  12. AnalysisService → RuleBasedSummarizer: summarize(facts)
  13. RuleBasedSummarizer --> AnalysisService: Summary from UXO density
  14. AnalysisService → HazardRepository (PostGIS): save analysis (status = fallback)
[bbox larger than 2,500 km²]   (red)
  15. FastAPI /api/analyze --> Map UI: 422 "Area too large"

After the fragment:
17. AnalysisService --> FastAPI /api/analyze: AIAnalysis
18. FastAPI /api/analyze --> Map UI: 200 {risk_level, summary, zones}
19. Map UI --> GIS Analyst: highlight zones + show summary card
```

### 3.2 UC-2 View the priority ranking

```
Draw a UML sequence diagram titled "UC-2: View priority ranking of hazard zones".
Lifelines: Demining Coordinator (actor), Dashboard UI (Next.js), FastAPI /api/priorities, PriorityService, HazardRepository (PostGIS), MonitoringService.

Messages:
1. Demining Coordinator → Dashboard UI: open "Priorities" tab
2. Dashboard UI → FastAPI /api/priorities: GET ?limit=10
3. FastAPI /api/priorities → PriorityService: topZones(10)
4. PriorityService → HazardRepository (PostGIS): priorityRanking(10)
5. HazardRepository (PostGIS) → HazardRepository (PostGIS): query v_priority_ranking (0.6·risk + 0.4·road importance) (self-call)

"alt" fragment:
[database available]
  6. HazardRepository (PostGIS) --> PriorityService: ranked zones
  7. PriorityService --> FastAPI /api/priorities: list[RankedZone]
  8. FastAPI /api/priorities --> Dashboard UI: 200 ranked list
  9. Dashboard UI --> Demining Coordinator: ranked table + zones on map
[database timeout > 5 s]   (red)
  10. HazardRepository (PostGIS) --> PriorityService: error
  11. PriorityService → MonitoringService: record(db_error)
  12. FastAPI /api/priorities --> Dashboard UI: 503 "Ranking temporarily unavailable"
  13. Dashboard UI --> Demining Coordinator: show last cached ranking with warning banner
```

### 3.3 UC-3 Record clearance progress

```
Draw a UML sequence diagram titled "UC-3: Record clearance progress".
Lifelines: Field Operator (actor), Clearance Form (Next.js), FastAPI /api/clearance, ClearanceService, PostgreSQL (clearance_records), MonitoringService.

Messages:
1. Field Operator → Clearance Form: enter district, date, cleared km², devices neutralized
2. Clearance Form → Clearance Form: client-side check of required fields (self-call)
3. Clearance Form → FastAPI /api/clearance: POST record

"alt" fragment:
[role = operator and data valid]
  4. FastAPI /api/clearance → ClearanceService: addRecord(user, record)
  5. ClearanceService → PostgreSQL (clearance_records): INSERT
  6. PostgreSQL (clearance_records) --> ClearanceService: record_id
  7. ClearanceService → MonitoringService: record(clearance_records_per_day)
  8. FastAPI /api/clearance --> Clearance Form: 201 Created
  9. Clearance Form --> Field Operator: updated progress bar (cleared / remaining km²)
[user is not an operator]   (red)
  10. FastAPI /api/clearance --> Clearance Form: 403 Forbidden
[cleared km² ≤ 0 or date in the future]   (red)
  11. PostgreSQL (clearance_records) --> ClearanceService: CHECK constraint violation
  12. FastAPI /api/clearance --> Clearance Form: 422 with field errors
  13. Clearance Form --> Field Operator: highlight invalid fields
```

### 3.4 (optional, for the Monitoring slide) Alert to Telegram

```
Draw a UML sequence diagram titled "Monitoring: alert to Telegram".
Lifelines: Scheduler (every 30 s), MonitoringService, alert_rules (PostgreSQL), TelegramNotifier, Telegram Bot API, Team Channel (actor).

Messages:
1. Scheduler (every 30 s) → MonitoringService: evaluate()
2. MonitoringService → alert_rules (PostgreSQL): load enabled rules
3. alert_rules (PostgreSQL) --> MonitoringService: 8 rules (system, business, ai)
4. MonitoringService → MonitoringService: compare metric value with threshold (self-call)
"alt" fragment:
[threshold breached]
  5. MonitoringService → alert_rules (PostgreSQL): insert alert_event
  6. MonitoringService → TelegramNotifier: send("[ALERT] ai_fallback_rate_pct = 25 % (threshold > 20 %)")
  7. TelegramNotifier → Telegram Bot API: POST sendMessage
  8. Telegram Bot API --> Team Channel (actor): alert message
  9. TelegramNotifier --> MonitoringService: delivered = true
[Telegram API fails]   (red)
  10. TelegramNotifier --> MonitoringService: delivered = false, retry in 60 s
[all metrics within threshold]
  11. MonitoringService --> Scheduler (every 30 s): no alert
```

---

## 4. AI pipeline (slide: AI)

```
Draw a left-to-right flow diagram titled "MinaR AI feature: area risk summary".
Rounded boxes connected by teal arrows:
"Analyst draws area" → "FastAPI: validate bbox + role" → "PostGIS facts: zones, soil, UXO density" → "Prompt v1 (facts only)" → "Gemini 2.5 Flash (server-side key)" → diamond "Output valid? (JSON schema, risk_level enum, ≤ 80 words, no invented data)".
From the diamond:
  green arrow "yes" → "Show summary + save status = ok"
  red arrow "no / timeout 30 s" → "Rule-based fallback from UXO density" → "Show summary + save status = fallback"
Both end boxes have an arrow down to a box "Metrics: latency, fallback rate → Telegram alert if fallback > 20 %".
Under the diagram, a small grey box labelled "Evaluation on test set: [N] areas — format-valid [x] %, risk level agrees with rule baseline [y] %, p95 latency [z] s".
Keep the square brackets exactly as written; they are placeholders.
```

## 5. System architecture (optional, slide: System)

```
Draw a layered architecture diagram titled "MinaR — System architecture".
Four horizontal layers from top to bottom, each a wide rounded rectangle with a label on the left:
"Frontend": boxes "Next.js + React", "Leaflet map", "Tailwind UI"
"Backend (REST API)": boxes "FastAPI", "AnalysisService", "PriorityService", "MonitoringService"
"Data": boxes "PostgreSQL + PostGIS"
"External services": boxes "Copernicus Sentinel-2", "Open-Meteo / OpenWeather", "Gemini API", "Telegram Bot API"
Arrows: Frontend → FastAPI labelled "HTTPS / JSON"; FastAPI → PostgreSQL + PostGIS labelled "SQL"; AnalysisService → Gemini API; FastAPI → Copernicus Sentinel-2; FastAPI → Open-Meteo / OpenWeather; MonitoringService → Telegram Bot API labelled "alerts".
A small lock symbol next to the backend layer with the text "API keys in .env (server only)".
```
