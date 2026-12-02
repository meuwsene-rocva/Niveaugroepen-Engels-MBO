# Uitgebreide Bouwhandleiding: Offline Windows-applicatie *Engels op Niveau (MBO)*

**Versie:** 1.0 · **Doelplatform:** Windows 10 / 11 (64-bit, 100% offline) · **Stack:** Python 3.12 · IFTTT-regelengine · SQLite (WAL) · Kleine Lokale LLM's (GGUF) · Faster-Whisper · PyInstaller + Inno Setup 6
**Licentie:** Lesinhoud & documentatie **CC BY-SA 4.0** (100% eigen en rechtenvrij) · Code & startersjabloon **MIT**

> **Doel van dit document:** Deze bouwhandleiding is de complete blauwdruk waarmee je het volledige, al gebouwde rechtenvrije MBO-niveaugroepenpakket (**ERK A2, B1, B2 en C1**) omzet in een **zelfstandig, installeerbaar Windows-programma (`EngelsOpNiveau_Setup_v1.0.exe`)**. Studenten beginnen met een interactieve **nulmeting van de vier vaardigheden** (Lezen, Luisteren, Schrijven en Spreken), krijgen via **Python IFTTT-regels** automatisch het juiste niveau toegewezen en doorlopen daarna een **Simpel Curriculum in 4 overzichtelijke blokken** — volledig offline, zonder cloudkosten en 100% AVG-proof.

---

## Inhoudsopgave

1. Visie, Simpel Curriculum-model & Systeemarchitectuur
2. Volledige Inventaris van Bestaande Projectbestanden (GitHub & Google Drive)
3. Windows Ontwikkelomgeving & Keuze van de Gebruikersinterface
4. Python IFTTT-Architectuur (If-This-Then-That) — Alle 12 Regels
5. Offline SQLite Database-ontwerp, UAC-veiligheid & Seed-import
6. Interactieve 4-Vaardigheden Nulmeting voor Studenten (Lezen, Luisteren, Schrijven, Spreken)
7. Kleine Lokale LLM-modellen & Offline Spraak (GGUF, Whisper, AVG & EU AI Act)
8. Simpel Curriculum (4 Blokken) vs. Volledig Portfolio-profiel
9. Verpakken tot Installeerbaar Windows-bestand (`.exe`, Model Pack & Intune)
10. Offline Testplan (Vliegtuigmodus), Beheer & Stappenplan om Vandaag te Starten

<!-- PAGEBREAK -->

## 1. Visie, Simpel Curriculum-model & Systeemarchitectuur

### 1.1 Pedagogische kern: eerst meten, dan op het juiste niveau starten

Veel MBO-studenten stromen binnen met enorme niveauverschillen in Engels: van beginnend **A2** tot vlot **B2/C1**. In plaats van iedere klas hetzelfde tempo op te leggen, werkt deze applicatie vanuit één heldere leerlijn:

1. **Stap 1 — Interactieve Nulmeting (4 vaardigheden):** Aan het begin van het traject maakt elke student in de Windows-applicatie de nulmeting op **Lezen, Luisteren, Schrijven en Spreken** (Track Regulier op B1-niveau voor mbo 2/3/4, of Track Hoog/Tweetalig op B2-niveau).
2. **Stap 2 — Automatische Niveautoewijzing (IFTTT):** Zodra alle vier de vaardigheden zijn beoordeeld, berekent de Python IFTTT-engine het gemiddelde, signaleert scheve vaardigheidsprofielen (verschil ≥ 30% tussen sterkste en zwakste vaardigheid) en plaatst de student direct in **A2 (Starters)**, **B1 (Apprentice)**, **B2 (Mastery)** of **C1 (Perfectionist)**.
3. **Stap 3 — Simpel Curriculum in 4 blokken per niveau:** De student ziet een rustige, overzichtelijke voortgangsbalk met slechts **vier kernblokken** per niveau (met een docentenschakelaar om optioneel het volledige portfolio met boekopdrachten en deeltoetsen open te zetten).
4. **Stap 4 — Doorstroom & Niveaucertificaat:** Bij ≥ 70% gemiddeld op de afsluitende 4-vaardighedentoets (en geen enkele vaardigheid onder de 40%) genereert de applicatie lokaal een **PDF-niveaucertificaat** en schakelt de student door naar het volgende ERK-niveau.

### 1.2 Waarom 100% offline op Windows?

Een volledig offline desktopapplicatie biedt voor MBO-scholen vijf doorslaggevende voordelen:

- **Geen cloud-afhankelijkheid of terugkerende licentiekosten:** Werkt tijdens toetsen ook zonder wifi, op afgeschermde examenlaptops of in vliegtuigmodus.
- **100% AVG/GDPR-compliant by design:** Namen, studentnummers, geschreven teksten en microfoonopnames verlaten de Windows-laptop nooit.
- **Anti-spiek & AI-proof toetsen:** Omdat de applicatie lokaal draait zonder open browser en met afgeschermde antwoordsleutels (`confidential = 1`), kunnen summatieve toetsen en de nulmeting zonder internet worden afgenomen.
- **Kleine lokale AI-ondersteuning zonder datalek:** Een lokaal GGUF-taalmodel (3B–7B parameters) en `faster-whisper` geven directe rubric-feedback en een voorlopig scoreadvies zonder dat studentenwerk naar externe servers gaat.
- **Direct hergebruik van al gemaakte content:** Alle 36 modulaire JSON-bestanden, 30 honderdpuntenrubrics, 1.427 vragen en 61 eigen MP3-luisterfragmenten liggen al gevalideerd en rechtenvrij klaar.

### 1.3 Gelaagde Systeemarchitectuur

```text
+-----------------------------------------------------------------------------+
|                ENGELS OP NIVEAU — WINDOWS DESKTOP (.exe)                    |
+-----------------------------------------------------------------------------+
|  1. PRESENTATIELAAG (UI)                                                    |
|     - pywebview (Windows Edge WebView2) met lokale HTML/React/CSS-UI        |
|       (of alternatief: PySide6 / CustomTkinter native Python-venster)       |
|     - Studentmodus (Nulmeting, Simpel 4-blokken dashboard, Oefenbank)       |
|     - Docentmodus (PIN-beveiligd: AI-beoordelingen goedkeuren, klassenoverz)|
+--------------------------------------+--------------------------------------+
                                       | HTTP localhost (127.0.0.1, willek. poort)
                                       v
+-----------------------------------------------------------------------------+
|  2. APPLICATIE- & REGELMOTOR (Python 3.12 + FastAPI)                        |
|     +-----------------------------+   +----------------------------------+  |
|     |   IFTTT Rule Engine         |   |   Offline AI & Speech Services   |  |
|     |   (starter/ifttt_engine.py) |   |   - llama-cpp-python (GGUF LLM)  |  |
|     |   - 12 regels (R01..R12)    |   |   - faster-whisper (Microfoon)   |  |
|     |   - Event-driven triggers   |   |   - 100p Rubric JSON-evaluator   |  |
|     |   - Auditlog in SQLite      |   |   - Human-in-the-loop vlag       |  |
|     +--------------+--------------+   +----------------+-----------------+  |
+--------------------+-----------------------------------+--------------------+
                     |                                   |
                     v                                   v
+-----------------------------------------------------------------------------+
|  3. LOKALE OPSLAG & BESTANDSLAAG (Windows UAC-veilig gescheiden)            |
|     A. Alleen-lezen programma-assets  -> C:\Program Files\Engels op Niveau\ |
|        - engels_op_niveau_seed.db (2,3 MB sjabloon)                         |
|        - assets/content/          (2,8 MB bron-JSON's: flashcards/theorie)  |
|        - assets/audio/            (180 MB: 61 rechtenvrije MP3's)           |
|     B. Schrijfbare gebruikersdata     -> %LOCALAPPDATA%\EngelsOpNiveau\     |
|        - data/engels_op_niveau.db (SQLite 3 in WAL-modus + back-ups)        |
|        - recordings/              (lokale WAV-opnames voor Spreken)         |
|        - exports/                 (PDF-certificaten & DOCX/CSV-rapporten)   |
|        - models/                  (GGUF LLM 2-4 GB + Whisper-model)         |
+-----------------------------------------------------------------------------+
```

<!-- PAGEBREAK -->

## 2. Volledige Inventaris van Bestaande Projectbestanden

Voordat je begint met bouwen is het belangrijk te weten dat **alle onderwijskundige inhoud, audio, rubrics en toetsen al 100% compleet, gevalideerd en rechtenvrij zijn opgeleverd**. Je hoeft geen enkele tekst, luistervraag of rubric meer zelf te schrijven.

### 2.1 Wat staat er in de GitHub-repository?

Repository: `https://github.com/meuwsene-rocva/Niveaugroepen-Engels-MBO` (branch `main`)

| Map / Bestand | Omvang | Inhoud & Direct Hergebruik in de Windows-app |
|---|---|---|
| `content/curriculum_meta.json` | 21 KB | Alle spelregels (70%-cesuur, 10 weken, 4 pogingen, 40%-ondergrens), 4 ERK-niveaus en 32 portfolio-onderdelen. |
| `content/niveaumeting/niveaumeting_config.json` | 70 KB | Complete 4-vaardigheden instaptoets voor **Track Regulier (B1)** en **Track Hoog/Tweetalig (B2)** incl. teksten, dialogen, 48 vragen/opdrachten en 4 rubrics. |
| `content/{a2,b1,b2,c1}/` | 2,8 MB (36 JSON's) | Per niveau 9 modulaire JSON-bestanden: `meta`, `modules`, `vocabulary`, `grammar`, `erk_units`, `books`, `final_test`, `listening_tracks`, `rubrics`. |
| `dist/audio/{niveaumeting,a2,b1,b2,c1}/` | 180 MB (61 MP3's) | Alle 61 meerstemmige, rechtenvrije Engelse luisterfragmenten (4 Niveaumeting, 11 A2, 13 B1, 14 B2, 19 C1). Direct afspeelbaar in de Windows-app! |
| `dist/docs/` | 6,5 MB (54 bestanden) | 27 vormgegeven PDF's (~947 pagina's) + 27 bewerkbare DOCX'en (Algemene gidsen, Niveaumeting, Studentenbundels, Beoordelingsboekjes, Docentenmappen, Eindtoetsen). |
| `dist/canvas/` | 148 MB (5 `.imscc`) | Kant-en-klare Canvas LMS-importpakketten voor Niveaumeting en A2–C1. |
| `app/` | React/Vite/TS | Bestaande online web-app (live op GitHub Pages: `https://meuwsene-rocva.github.io/Niveaugroepen-Engels-MBO/`). Kan direct als frontend in `pywebview` dienen! |
| `scripts/level_loader.py` | 9 KB | Standaard Python-bibliotheek (zero dependencies) om alle 9 modulaire JSON's per niveau samen te voegen. |
| `docs/offline-windows/starter/` | 8 bestanden | Kant-en-klare Python/SQLite/IFTTT/LLM/PyInstaller/Inno Setup starterkit (zie tabel 2.3). |

### 2.2 Wat staat er in Google Drive (`Niveaugroepen MVT/`)?

De projectmap in Google Drive (`Niveaugroepen MVT/`) bevat twee strikt gescheiden hoofdmappen plus directe kopieën van deze handleiding:

- **`Opzet en curriculum/`** *(alleen-lezen archief)*: Oorspronkelijke ideeën en oudere bronbestanden. Deze map blijft onaangeroerd en wordt **niet** gekopieerd in de rechtenvrije app.
- **`Niveaugroepen Tool/`** *(100% rechtenvrij productiepakket — 120 lesbestanden + deze bouwhandleiding)*:
  - `00_Algemeen/` — 3 PDF's + 3 DOCX'en (Visie, Docentenhandleiding, Studentengids).
  - `00_Niveaumeting/` — 4 PDF's + 4 DOCX'en + `Audio/` (4 MP3's).
  - `01_Niveau_A2_Starters/` — 5 PDF's + 5 DOCX'en + `Audio/` (11 MP3's).
  - `02_Niveau_B1_Apprentice/` — 5 PDF's + 5 DOCX'en + `Audio/` (13 MP3's).
  - `03_Niveau_B2_Mastery/` — 5 PDF's + 5 DOCX'en + `Audio/` (14 MP3's).
  - `04_Niveau_C1_Perfectionist/` — 5 PDF's + 5 DOCX'en + `Audio/` (19 MP3's).
  - `05_Canvas_Importpakketten/` — 5 `.imscc` Canvas-cursussen.
  - `06_Offline_Windows_App_Bouwhandleiding/` — Deze bouwhandleiding (`.pdf`, `.docx`, `.md`) + de complete `starter/`-map inclusief de voorgevulde SQLite-database `engels_op_niveau_seed.db`!

### 2.3 Inhoud van de meegeleverde Starterkit (`docs/offline-windows/starter/`)

| Bestand | Functie | Status |
|---|---|---|
| `schema.sql` | Compleet SQLite-schema met 12 tabellen, WAL-modus, foreign keys en indexen. | Getest |
| `ifttt_rules.json` | Alle 12 declaratieve IFTTT-regels (`R01` t/m `R12`) voor plaatsing, herstel en doorstroom. | Getest |
| `ifttt_engine.py` | Werkende Python IFTTT-engine (laadt JSON of SQLite, voert acties uit, logt elke beslissing). | Zelftest geslaagd |
| `llm_rubric_evaluator.py` | Offline evaluator voor `llama-cpp-python` (GGUF) én lokale Ollama met 100p-clamping en `human_approved=False`. | Integratie getest |
| `seed_sqlite_from_content.py` | Bouwt de complete SQLite-database rechtstreeks vanuit `content/` en `ifttt_rules.json`. | Getest (1.427 vragen) |
| `engels_op_niveau_seed.db` | Kant-en-klaar gevulde SQLite-database (2,33 MB, 0 persoonsgegevens, direct inzetbaar). | Gevalideerd (in Drive) |
| `requirements-windows.txt` | Vastgepinde Python 3.11/3.12 Windows-pakketten incl. CPU/CUDA-instructies. | Compleet |
| `engels_op_niveau.spec` | PyInstaller `--onedir` configuratie voor snelle start zonder valse virusmeldingen. | Compleet |
| `setup_engels_op_niveau.iss` | Inno Setup 6 script dat `EngelsOpNiveau_Setup_v1.0.exe` bouwt met Intune-support. | Compleet |

<!-- PAGEBREAK -->

## 3. Windows Ontwikkelomgeving & Keuze van de Gebruikersinterface

### 3.1 Benodigde gratis tools op je Windows-ontwikkel-PC

Installeer op een Windows 10/11 (64-bit) ontwikkelmachine de volgende vier gratis programma's:

1. **Python 3.12 (64-bit)** via `https://www.python.org/downloads/windows/` — vink tijdens installatie **"Add python.exe to PATH"** aan.
2. **Git for Windows** via `https://git-scm.com/download/win` — om de GitHub-repository te klonen.
3. **Visual Studio Code** (optioneel, sterk aanbevolen) met de Python-extensie.
4. **Inno Setup 6** via `https://jrsoftware.org/isinfo.php` — om de uiteindelijke `.exe`-installer te bouwen.

> **Geen C++-compiler nodig voor kleine LLM's:** Voor `llama-cpp-python` hoef je geen 6 GB Visual Studio Build Tools te installeren als je de voorgecompileerde Windows CPU- of CUDA-wheels gebruikt (zie stap 3.2).

### 3.2 Virtuele omgeving opzetten (PowerShell)

```powershell
# 1. Kloon de repository met alle rechtenvrije lesinhoud en starterkit
git clone https://github.com/meuwsene-rocva/Niveaugroepen-Engels-MBO.git
cd Niveaugroepen-Engels-MBO

# 2. Maak een schone Python 3.12 virtuele omgeving aan
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1

# 3. Installeer llama-cpp-python via voorgecompileerde Windows CPU-wheel
python -m pip install --upgrade pip
pip install llama-cpp-python==0.3.8 `
  --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu

# 4. Installeer overige afhankelijkheden
pip install -r docs\offline-windows\starter\requirements-windows.txt

# 5. Test direct de starterkit en bouw de lokale SQLite-database
python docs\offline-windows\starter\ifttt_engine.py
python docs\offline-windows\starter\seed_sqlite_from_content.py `
  --out assets\db\engels_op_niveau_seed.db
```

### 3.3 Keuze van de UI-architectuur op Windows

Je hebt in Python drie sterke opties voor de gebruikersinterface. Onderstaande vergelijking helpt je de juiste keuze vast te leggen:

| Optie | Technologie | Voordelen | Aandachtspunten | Advies |
|---|---|---|---|---|
| **A (Aanbevolen)** | **`pywebview` + FastAPI + lokale HTML/JS (of bestaande `app/`)** | Gebruikt ingebouwde Windows Edge WebView2 (installer blijft klein); moderne leeromgeving met audio-speler, microfoonopname, flashcards en tabellen; directe herbruikbaarheid van `app/`. | Vereist basiskennis HTML/CSS/JS of hergebruik van de bestaande React-build (`app/dist/`). | **Beste keuze** voor een moderne MBO-studentapp. |
| **B** | **PySide6 (Qt for Python)** | 100% pure Python (geen HTML/JS); robuust voor formulieren, docenttabellen en lokale audio (`QtMultimedia`). | Zwaardere installer (+70 MB Qt DLL's); visuele opmaak via QSS vraagt meer tijd dan CSS. | Goed alternatief als je uitsluitend in Python wilt programmeren. |
| **C** | **CustomTkinter** | Zeer snelle leercurve; lichte installer (~25 MB); strakke moderne knoppen. | Beperkte ondersteuning voor rijke leespassages, tabellen en ingebedde audio-controls. | Alleen aanbevolen voor een minimalistische beheertool. |

### 3.4 Aanbevolen mappenstructuur van je Windows-appproject

```text
engels_op_niveau_desktop/
├── src/
│   ├── main.py                  # FastAPI op 127.0.0.1 + pywebview-venster
│   ├── paths.py                 # Scheidt app-map van %LOCALAPPDATA%
│   ├── db.py                    # SQLite (WAL, foreign keys, queries)
│   ├── ifttt_engine.py          # Uit starter/ifttt_engine.py
│   ├── ifttt_handlers.py        # Koppelt IFTTT-acties aan SQLite & PDF
│   ├── llm_rubric_evaluator.py  # Uit starter/llm_rubric_evaluator.py
│   ├── speech_service.py        # Microfoon + offline faster-whisper
│   ├── cert_generator.py        # Lokale PDF-certificaten (ReportLab)
│   └── api/
│       ├── placement.py         # 4-vaardigheden nulmeting API
│       ├── student.py           # 4-blokken dashboard, oefenbank, audio
│       └── teacher.py           # PIN-beveiligd: AI-akkoord & export
├── assets/
│   ├── content/                 # Kopie van repo content/ (2,8 MB)
│   ├── audio/                   # Kopie van dist/audio/ (61 MP3, 180 MB)
│   ├── db/
│   │   ├── schema.sql
│   │   └── engels_op_niveau_seed.db
│   ├── ifttt/
│   │   └── ifttt_rules.json
│   └── web_dist/                # Lokale HTML/CSS/JS build (app/dist/)
├── engels_op_niveau.spec        # PyInstaller --onedir configuratie
└── setup_engels_op_niveau.iss   # Inno Setup 6 Windows-installer
```

### 3.5 Minimale opstartcode (`src/main.py`) voor `pywebview` + FastAPI

```python
import socket
import threading
import uvicorn
import webview
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from paths import get_asset_path, init_user_storage

app = FastAPI(title="Engels op Niveau — Offline Engine")

def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]

def start_api(port: int) -> None:
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")

if __name__ == "__main__":
    db_path = init_user_storage()  # Kopieert seed-db naar %LOCALAPPDATA%
    audio_dir = str(get_asset_path("assets/audio"))
    web_dir = str(get_asset_path("assets/web_dist"))
    app.mount("/audio", StaticFiles(directory=audio_dir), name="audio")
    app.mount("/", StaticFiles(directory=web_dir, html=True), name="ui")

    port = find_free_port()
    server = threading.Thread(target=start_api, args=(port,), daemon=True)
    server.start()

    webview.create_window(
        title="Engels op Niveau (MBO) — Offline",
        url=f"http://127.0.0.1:{port}/",
        width=1280,
        height=820,
        min_size=(1024, 680),
    )
    webview.start()
```

<!-- PAGEBREAK -->

## 4. Python IFTTT-Architectuur (If-This-Then-That)

### 4.1 Waarom een declaratieve IFTTT-structuur?

In plaats van onderwijsregels (zoals *"bij gemiddeld < 50% op B1-nulmeting plaats in A2"* of *"na 4 pogingen blokkeer zelfstandige herkansing"*) hard in verspreide Python `if/else`-blokken te programmeren, legt onze architectuur **alle beslisregels vast als data** in `ifttt_rules.json` en de SQLite-tabel `ifttt_rules`.

Dit levert drie grote voordelen op voor een schoolorganisatie:

- **Transparantie & verantwoording (examencommissie):** Elke automatische niveautoewijzing of blokkade wordt met exacte payload en gevuurde regel opgeslagen in `ifttt_event_log`.
- **Aanpasbaar zonder hercompileren:** Wil een opleiding volgend jaar de cesuur wijzigen van 70% naar 75%, of een extra herstelregel toevoegen? Een docent-beheerder past de JSON/SQLite-regel aan zonder de `.exe` opnieuw te hoeven bouwen.
- **Volledig modulair:** De engine (`starter/ifttt_engine.py`) ondersteunt `all`- en `any`-voorwaarden met de operatoren `eq`, `neq`, `lt`, `lte`, `gt`, `gte` en `in`.

### 4.2 De Event-Flow van de IFTTT-engine

```text
+--------------------------------------------------------------------------+
| 1. ACTIE IN APP                                                          |
|    Student rondt de 4-vaardigheden nulmeting af (Track Regulier B1)      |
+------------------------------------+-------------------------------------+
                                     |
                                     v
+--------------------------------------------------------------------------+
| 2. GESTANDAARDISEERD EVENT & PAYLOAD                                     |
|    event: "placement.completed"                                          |
|    { track_id: "regulier_b1", reading: 85, listening: 80,                |
|      writing: 35, speaking: 45, average_pct: 61.25, spread: 50 }         |
+------------------------------------+-------------------------------------+
                                     |
                                     v
+--------------------------------------------------------------------------+
| 3. PYTHON IFTTT-ENGINE (evalueert actieve regels uit SQLite op priority) |
|    [MATCH] R02_PLACEMENT_REGULIER_KEEP_B1    (50 <= 61.25 < 70)          |
|    [MATCH] R07_PLACEMENT_SKEWED_PROFILE_ALERT (spread 50 >= 30)          |
|    -> Schrijft volledig auditspoor weg in tabel `ifttt_event_log`        |
+------------------------------------+-------------------------------------+
                                     |
                                     v
+--------------------------------------------------------------------------+
| 4. UITGEVOERDE ACTIES IN SQLITE & UI                                     |
|    1) assign_level("b1")          3) flag_teacher_review("skewed")       |
|    2) create_enrollment("b1")     4) recommend_weakest_skill("writing")  |
+--------------------------------------------------------------------------+
```

### 4.3 Overzicht van alle 12 standaard IFTTT-regels (`starter/ifttt_rules.json`)

| Regel-ID | Trigger Event | ALS (Voorwaarden) | DAN (Acties) |
|---|---|---|---|
| `R01_PLACEMENT_REGULIER_DEMOTE_A2` | `placement.completed` | `track_id == "regulier_b1"` EN `average_pct < 50` | Wijs **A2 (Starters)** toe, maak inschrijving aan, toon startbericht. |
| `R02_PLACEMENT_REGULIER_KEEP_B1` | `placement.completed` | `track_id == "regulier_b1"` EN `50 <= average_pct < 70` | Wijs **B1 (Apprentice)** toe, maak inschrijving aan, toon startbericht. |
| `R03_PLACEMENT_REGULIER_PROMOTE_B2` | `placement.completed` | `track_id == "regulier_b1"` EN `average_pct >= 70` | Wijs **B2 (Mastery)** toe, maak inschrijving aan, toon startbericht. |
| `R04_PLACEMENT_HOOG_DEMOTE_B1` | `placement.completed` | `track_id == "hoog_b2"` EN `average_pct < 50` | Wijs **B1 (Apprentice)** toe, maak inschrijving aan, toon startbericht. |
| `R05_PLACEMENT_HOOG_KEEP_B2` | `placement.completed` | `track_id == "hoog_b2"` EN `50 <= average_pct < 70` | Wijs **B2 (Mastery)** toe, maak inschrijving aan, toon startbericht. |
| `R06_PLACEMENT_HOOG_PROMOTE_C1` | `placement.completed` | `track_id == "hoog_b2"` EN `average_pct >= 70` | Wijs **C1 (Perfectionist)** toe, maak inschrijving aan, toon startbericht. |
| `R07_PLACEMENT_SKEWED_PROFILE_ALERT` | `placement.completed` | `skill_spread_pct >= 30` (verschil hoogste − laagste vaardigheid) | Zet vlag `skewed_profile` voor docent + pin oefenpad op zwakste vaardigheid. |
| `R08_MODULE_FAIL_REMEDIATION` | `attempt.recorded` | `is_final_exam == false` EN `score_pct < 70` EN `attempt_number < 4` | Open gericht zelfstudie-herstelpad + vraag lokale LLM om korte studietip. |
| `R09_MAX_ATTEMPTS_TEACHER_ESCALATION` | `attempt.recorded` | `score_pct < 70` EN `attempt_number >= 4` | Blokkeer zelfstandig herkansen + stuur escalatievlag naar docent/SLB. |
| `R10_C1_BOOK1_ORAL_DEFENCE_GATE` | `attempt.recorded` | `module_id == "c1_book1"` EN `score_pct >= 70` EN `oral_defence_passed == false` | Status `awaiting_oral_defence`: verslag telt pas na mondelinge verdediging (5 min). |
| `R11_UNLOCK_FINAL_EXAM` | `portfolio.evaluated` | `all_required_modules_passed == true` EN `weeks_requirement_met == true` | Ontgrendel Afsluitende Toets (`final_exam_unlocked = 1`) + melding student. |
| `R12_FINAL_EXAM_PROMOTE_AND_CERTIFY` | `final_exam.completed` | `average_pct >= 70` EN `lowest_skill_pct >= 40` EN `teacher_approved == true` | Genereer PDF-niveaucertificaat + promoveer en schrijf in op volgend ERK-niveau. |

### 4.4 Koppelen van Python-actiehandlers aan de IFTTT-engine

In `src/ifttt_handlers.py` registreer je per actietype een korte Python-functie die de SQLite-database bijwerkt:

```python
import sqlite3
from ifttt_engine import IFTTTEngine

def build_runtime_engine(conn: sqlite3.Connection) -> IFTTTEngine:
    engine = IFTTTEngine.from_sqlite(conn)

    def handle_assign_level(payload: dict, params: dict) -> dict:
        conn.execute(
            "UPDATE placement_sessions "
            "SET recommended_level = ?, assigned_level = ?, "
            "status = 'completed', completed_at = datetime('now') "
            "WHERE id = ?",
            (params["level_id"], params["level_id"], payload["session_id"]),
        )
        return {"assigned_level": params["level_id"]}

    def handle_create_enrollment(payload: dict, params: dict) -> dict:
        conn.execute(
            "INSERT INTO student_enrollments (user_id, level_id, status) "
            "VALUES (?, ?, 'active')",
            (payload["user_id"], params["level_id"]),
        )
        return {"enrolled": params["level_id"]}

    def handle_flag_teacher(payload: dict, params: dict) -> dict:
        if params.get("flag") == "skewed_profile" and "session_id" in payload:
            conn.execute(
                "UPDATE placement_sessions "
                "SET skewed_profile_flag = 1 WHERE id = ?",
                (payload["session_id"],),
            )
        return {"flagged": params.get("flag")}

    engine.register_action("assign_level", handle_assign_level)
    engine.register_action("create_enrollment", handle_create_enrollment)
    engine.register_action("flag_teacher_review", handle_flag_teacher)
    return engine
```

<!-- PAGEBREAK -->

## 5. Offline SQLite Database-ontwerp, UAC-veiligheid & Seed-import

### 5.1 Cruciale Windows-regel: schrijf NOOIT naar `Program Files`!

Een veelgemaakte beginnersfout bij Windows-applicaties is het opslaan van `database.db` naast `EngelsOpNiveau.exe` in `C:\Program Files\Engels op Niveau\`. Op schoollaptops zonder administratorrechten blokkeert Windows UAC elke schrijfactie in `Program Files` met `PermissionError`.

**De juiste oplossing (ingebouwd in `setup_engels_op_niveau.iss`):**

- **Alleen-lezen programma- en sjabloonmap:** `C:\Program Files\Engels op Niveau\` (of `%LOCALAPPDATA%\Programs\Engels op Niveau\`). Hier staat de ongewijzigde `assets\db\engels_op_niveau_seed.db`.
- **Schrijfbare gebruikersmap:** `%LOCALAPPDATA%\EngelsOpNiveau\data\engels_op_niveau.db`. Bij de eerste keer starten kopieert de app (of de Inno Setup installer via de vlag `onlyifdoesntexist uninsneveruninstall`) de seed-database naar deze schrijfbare map. Bij een toekomstige app-update blijven alle studentresultaten behouden!

### 5.2 Overzicht van de 12 SQLite-tabellen (`starter/schema.sql`)

De database draait altijd met `PRAGMA foreign_keys = ON;` en `PRAGMA journal_mode = WAL;` (Write-Ahead Logging: voorkomt database-vergrendeling als de UI en achtergrond-LLM gelijktijdig lezen/schrijven).

| # | Tabelnaam | Rol & Gevulde Startdata (Seed) |
|---|---|---|
| 1 | `users` | Studenten, docenten, SLB'ers en beheerders incl. `curriculum_mode` (`simple` / `full`) en optionele Argon2-pincode. Start leeg (0 rijen — AVG-schoon). |
| 2 | `curriculum_levels` | De 4 ERK-niveaus (`a2`, `b1`, `b2`, `c1`) met kleurcode, instructietaal, doorstroomkoppeling (`next_level_id`) en drempelwaarden. |
| 3 | `curriculum_modules` | **36 modules** (alle 32 portfolio-onderdelen + 4 afsluitende eindtoetsblokken), elk gekoppeld aan één van de 4 `simple_pillar`-blokken én `required_in_simple` / `required_in_full`. |
| 4 | `rubrics` | **30 gevalideerde 100-puntenrubrics** (26 niveaurubrics + 4 nulmetingrubrics) als gestructureerde JSON voor zowel menselijk als lokaal LLM-nakijken. |
| 5 | `question_items` | **1.427 vragen en opdrachten** met strikt `confidential`-label (`0` = zelfstudie student, `1` = afgeschermde toets/nulmeting) en 302 directe MP3-koppelingen. |
| 6 | `placement_sessions` | Slaat elke 4-vaardigheden nulmeting op: deelscores (Lezen/Luisteren/Schrijven/Spreken), gemiddelde, aanbevolen en definitief toegewezen niveau, en `skewed_profile_flag`. |
| 7 | `placement_responses` | Individuele antwoorden, geschreven teksten, lokale WAV-opnamepaden, automatische scores, LLM-voorstel en docent-eindscore per nulmeting. |
| 8 | `student_enrollments` | Actieve en afgeronde inschrijvingen van een student per niveau, inclusief `weeks_on_level`, `final_exam_unlocked` en `certificate_path`. |
| 9 | `assessment_attempts` | Alle module- en eindtoetspogingen (harde `CHECK (attempt_number BETWEEN 1 AND 4)`), 70%-uitkomst, rubric-detailscores en `oral_defence_passed` voor C1 Book 1. |
| 10 | `ifttt_rules` | Alle **12 declaratieve IFTTT-regels** (`R01` t/m `R12`), live in-/uitschakelbaar en aanpasbaar. |
| 11 | `ifttt_event_log` | Onveranderlijk auditlogboek van elk afgevuurd event, getoetste regel en uitgevoerde actie. |
| 12 | `llm_evaluations` | Volledig AVG/EU AI Act-auditspoor van elke lokale LLM-beoordeling: gebruikt GGUF-model, Whisper-transcript, JSON-uitvoer, `human_approved` (standaard `0`) en docentgoedkeuring. |

### 5.3 Exacte geverifieerde inhoud van `engels_op_niveau_seed.db`

Het meegeleverde script `starter/seed_sqlite_from_content.py` is getest tegen de volledige `content/`-map en produceert een compact enkelvoudig bestand van **2,33 MB** met de volgende exacte aantallen:

| Scope (question_items) | Vertrouwelijk (confidential) | Aantal items | Inhoud |
|---|---|---|---|
| `self_study` | `0` (zichtbaar voor student) | **874** | Woordenschat-, grammatica- en ERK Lees-/Luisteroefeningen over A2–C1. |
| `placement` | `1` (afgeschermd) | **48** | Nulmeting Regulier (B1) & Hoog (B2): 24 lezen, 20 luisteren, 2 schrijven, 2 spreken. |
| `summative_test` | `1` (afgeschermd) | **407** | Summatieve woordenschat-, collocatie-, grammatica- en ERK-deeltoetsen. |
| `final_exam` | `1` (afgeschermd) | **98** | Afsluitende 4-vaardighedentoetsen voor A2, B1, B2 en C1. |
| **Totaal** | — | **1.427** | **Waarvan 302 luisteritems direct gekoppeld aan een eigen MP3-pad.** |

### 5.4 Back-ups en uitwisseling tussen student- en docentlaptops

Omdat SQLite in een enkel bestand werkt, maak je een veilige live back-up zonder de app af te sluiten via Python's ingebouwde `sqlite3.Connection.backup()`-API:

```python
import sqlite3
from datetime import datetime
from pathlib import Path

def create_safe_backup(live_db: Path, backup_dir: Path) -> Path:
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = backup_dir / f"engels_op_niveau_backup_{stamp}.db"
    with sqlite3.connect(live_db) as src, sqlite3.connect(target) as dst:
        src.backup(dst)
    return target
```

> **Tip voor scholen zonder centrale server:** Laat studenten aan het eind van de nulmeting of een toets met één klik een **versleuteld JSON/ZIP-inleverpakketje** (`.eonpack`) exporteren op USB, OneDrive of Canvas; de docent importeert de hele klas in één keer in zijn eigen offline docentexemplaar.

<!-- PAGEBREAK -->

## 6. Interactieve 4-Vaardigheden Nulmeting voor Studenten

De kernwens voor het vereenvoudigde curriculum is dat studenten **bij het begin zelfstandig een nulmeting van alle vier de vaardigheden kunnen maken**, waarna de applicatie hen direct op het passende ERK-niveau plaatst. Alle teksten, luister-MP3's, vragen, schrijfopdrachten, spreekkaarten en rubrics hiervoor zitten al in `engels_op_niveau_seed.db` (`scope = 'placement'`).

### 6.1 Kies de juiste start-track bij aanvang

Bij het openen van de nulmeting kiest de student (of vooraf ingesteld door de docent op basis van opleiding) één van de twee tracks:

- **Track Regulier (`regulier_b1` — meting op B1):** Voor mbo-niveau 2, niveau 3 en regulier mbo-niveau 4. Uitkomsten: **A2** (< 50%), **B1** (50–69%) of **B2** (≥ 70%).
- **Track Hoog / Tweetalig (`hoog_b2` — meting op B2):** Voor tweetalig mbo, internationale opleidingen en sterke instromers. Uitkomsten: **B1** (< 50%), **B2** (50–69%) of **C1** (≥ 70%).

### 6.2 De vier schermen van de nulmeting (Wizard-flow)

| Stap | Vaardigheid | Inhoud uit database (placement) | Beoordelingsmethode (100% offline) | Richtduur |
|---|---|---|---|---|
| **1** | **Lezen (Reading)** | 2 authentieke teksten + 12 vragen (meerkeuze, juist/onjuist, kort open antwoord). | Meerkeuze & juist/onjuist direct **deterministisch** (100% exact); korte open antwoorden via sleutelwoorden + optionele LLM-check. | 25–35 min |
| **2** | **Luisteren (Listening)** | 2 eigen multi-voice MP3-tracks (`niveaumeting_b1/b2_track1/2.mp3`) + 10 vragen. Audio speelt max. **2× af** (teller vergrendelt na 2e keer). | Directe deterministische nakijkscore in Python uit `question_items.answer_key`. | 20–30 min |
| **3** | **Schrijven (Writing)** | 1 beroepsgerichte praktijkopdracht met duidelijke eisen en woordenteller (plakken/Ctrl+V geblokkeerd in toetsveld!). | Lokale **GGUF LLM-rubric-evaluator** geeft binnen 5–15 sec een voorlopige 100-puntenscore + 2 tips; docent accordeert in Docentmodus. | 25–30 min |
| **4** | **Spreken (Speaking)** | 1 spreekkaart (Deel 1: korte pitch; Deel 2: 3–4 vervolgvragen). Student neemt antwoorden op via laptopmicrofoon (`sounddevice`). | **Faster-Whisper** transcribeert lokaal naar tekst + meet spreekduur/tempo; **GGUF LLM** scoort voorlopig op de 100p spreek-rubric; WAV-opname blijft bewaard voor docentcheck. | 10–15 min |

### 6.3 Directe niveautoewijzing en twee werkwijzen (Direct vs. Docent-akkoord)

Zodra de student op **"Nulmeting afronden"** klikt, berekent `calculate_placement_payload()` het profiel en vuurt het event `placement.completed` af op de IFTTT-engine:

- **Modus A — Directe voorlopige plaatsing (aanbevolen voor vlotte start in week 1):** Lezen en Luisteren zijn direct definitief; Schrijven en Spreken krijgen het voorlopige lokale LLM-scoreadvies. De IFTTT-engine plaatst de student **direct** in het voorlopige startniveau (`A2`, `B1`, `B2` of `C1`) zodat de student meteen kan oefenen, terwijl de sessie in het docentdashboard gemarkeerd blijft met *"Wacht op docentakkoord"* (`human_approved = 0`).
- **Modus B — Strikte examenmodus:** De student ziet direct de eigen scores voor Lezen en Luisteren en de melding *"Je schrijf- en spreekwerk staat klaar voor je docent"*. Pas nadat de docent de voorlopige LLM-scores heeft bevestigd of bijgesteld, vuurt `placement.completed` en wordt het definitieve niveau vrijgegeven.

### 6.4 Omgaan met scheve vaardigheidsprofielen (Regel `R07`)

Veel MBO-studenten scoren hoog op Lezen/Luisteren (bijv. 85% door gaming en series), maar laag op Schrijven (bijv. 35%). Dankzij **IFTTT-regel `R07_PLACEMENT_SKEWED_PROFILE_ALERT`** herkent de applicatie automatisch elk profiel met `max(scores) - min(scores) >= 30%`:

- De student krijgt een extra focusbadge op de zwakste vaardigheid (bijv. *"Extra focus: Schrijven"*).
- Het docentdashboard toont een duidelijk oranje signaal zodat docent en student tijdens het intakegesprek gericht een maatwerkafspraak kunnen maken.

<!-- PAGEBREAK -->

## 7. Kleine Lokale LLM-modellen & Offline Spraak

### 7.1 Welke kleine LLM-modellen draaien vloeiend op Windows-schoollaptops?

Voor het beoordelen van korte MBO-schrijfteksten (60–350 woorden) en Whisper-transcripten op basis van een 100-puntenrubric heb je **geen gigantisch cloudmodel nodig**. Moderne kleine instructiemodellen (3B tot 8B parameters, gekwantiseerd naar **GGUF `Q4_K_M`**) leveren verrassend stabiele JSON-rubricscores op gewone CPU-laptops:

| Profiel / Hardware | Aanbevolen GGUF-model (Q4_K_M) | Grootte | RAM nodig | Snelheid per taak (CPU) | Sterkte |
|---|---|---|---|---|---|
| **Standaard schoollaptop** (8 GB RAM, i5/Ryzen 5, geen GPU) | **`Qwen2.5-3B-Instruct-Q4_K_M.gguf`** | ~2,0 GB | ~3,2 GB | 6 – 14 sec | Uitstekend in Engels én Nederlands; zeer betrouwbare gestructureerde JSON-uitvoer. |
| **Compact / ultra-snel alternatief** (8 GB RAM) | **`Phi-4-mini-instruct-Q4_K_M.gguf`** (3.8B) | ~2,4 GB | ~3,6 GB | 8 – 16 sec | Sterk in analytische rubric-redenering en Engelse grammatica. |
| **Docentlaptop / 16 GB RAM** (hoge nauwkeurigheid, B2/C1 essays) | **`Qwen2.5-7B-Instruct-Q4_K_M.gguf`** of **`gemma-3-4b-it-Q4_K_M.gguf`** | 2,5 – 4,7 GB | 5 – 7 GB | 12 – 28 sec (2–4 sec met GPU) | Beste nuances bij C1-essays en Nederlandse docentfeedback. |
| **Lokaal alternatief zonder eigen GGUF-beheer** | **Lokale Ollama** (`ollama pull qwen2.5:3b`) | ~2,0 GB | ~3,2 GB | 6 – 14 sec | Ideaal tijdens ontwikkeling; `starter/llm_rubric_evaluator.py` ondersteunt beide backends! |

> **Aanbeveling voor uitrol:** Gebruik **`Qwen2.5-3B-Instruct-Q4_K_M.gguf`** als standaardmodel voor studentenlaptops (8 GB RAM) en laat docenten op een 16 GB-laptop optioneel overschakelen naar **`Qwen2.5-7B-Instruct-Q4_K_M.gguf`** in het instellingenscherm.

### 7.2 Hoe voorkom je hallucinaties en ongeldige scores?

Kleine LLM's kunnen zonder strakke begrenzing soms een getal boven het maximum verzinnen of losse tekst rond de JSON zetten. In `starter/llm_rubric_evaluator.py` zijn vier harde vangnetten ingebouwd:

1. **Lage temperatuur (`temperature = 0.1`):** Maakt de rubric-beoordeling zo deterministisch en reproduceerbaar mogelijk.
2. **Afgedwongen JSON-uitvoer (`response_format={"type": "json_object"}`):** `llama-cpp-python` dwingt op tokenniveau geldig JSON af.
3. **Wiskundige clamping (`validate_and_clamp_llm_json`):** Elk criterium wordt door Python zelf begrensd tussen `0` en `max_points`, en het totaal wordt altijd opnieuw opgeteld tot maximaal 100 punten.
4. **Geen beslissing zonder mens (`human_approved = False`):** De evaluator slaat het resultaat uitsluitend op als voorlopig advies in `llm_evaluations`; voor officiële cijfers en promoties (regel `R12`) is `teacher_approved = True` verplicht.

### 7.3 Offline Spraakherkenning (`faster-whisper`) voor Spreken

Voor het onderdeel **Spreken** (zowel in de nulmeting als bij oefenpitches) neemt de app de microfoon op als 16 kHz mono WAV en transcribeert lokaal met **`faster-whisper`** (CTranslate2, 100% offline op CPU):

| Whisper-model (int8 op CPU) | Schijfruimte | RAM | Snelheid voor 2 min spraak | Advies |
|---|---|---|---|---|
| `tiny.en` | ~40 MB | ~250 MB | ~2–4 sec | Alleen voor zeer oude pc's (mist soms Nederlands accent in Engels). |
| **`base.en` (of `base`)** | **~75 MB** | **~400 MB** | **~4–8 sec** | **Standaard aanbevolen voor 8 GB laptops** (herkent ook licht Nederlands accent goed). |
| **`small` (meertalig)** | **~245 MB** | **~900 MB** | **~10–18 sec** | **Aanbevolen voor docentlaptops** (beste nauwkeurigheid op mbo-uitspraak). |

```python
# Voorbeeld src/speech_service.py (100% offline: local_files_only=True)
from pathlib import Path
import sounddevice as sd
import soundfile as sf
from faster_whisper import WhisperModel

def record_wav(out_path: Path, seconds: int = 90, rate: int = 16000) -> Path:
    audio = sd.rec(
        int(seconds * rate), samplerate=rate, channels=1, dtype="float32"
    )
    sd.wait()
    sf.write(str(out_path), audio, rate)
    return out_path

def transcribe_offline(wav_path: Path, model_dir: Path) -> dict:
    model = WhisperModel(
        str(model_dir), device="cpu", compute_type="int8",
        local_files_only=True,
    )
    segments, info = model.transcribe(
        str(wav_path), language="en", beam_size=3, vad_filter=True
    )
    text = " ".join(seg.text.strip() for seg in segments).strip()
    words = len(text.split())
    wpm = round(words / max(info.duration / 60.0, 0.1), 1)
    return {
        "transcript": text,
        "duration_sec": round(info.duration, 1),
        "word_count": words,
        "words_per_min": wpm,
    }
```

> **Belangrijk voor uitspraakbeoordeling:** Een teksttranscript alleen hoort geen uitspraak of intonatie. Daarom bewaart de applicatie **altijd** het originele `.wav`-bestand in `%LOCALAPPDATA%\EngelsOpNiveau\recordings\` en toont in het docentdashboard zowel het transcript + het LLM-advies als een directe afspeelknop om de student kort na te luisteren.

### 7.4 AVG/GDPR en EU AI Act (Hoog-risico Onderwijs-AI)

Onder de **EU AI Act** valt AI die gebruikt wordt voor toelating, plaatsing of toetsbeoordeling in het onderwijs in de categorie **hoog risico** wanneer deze *volledig autonoom* beslist. Deze applicatie is daarom ontworpen volgens het **Human-in-the-Loop (HITL)**-principe:

- **100% lokale verwerking:** Geen persoonsgegevens, opnames of teksten verlaten ooit de laptop (geen verwerkersovereenkomst met buitenlandse AI-aanbieders nodig).
- **Transparantie naar student:** Bij elke AI-feedback verschijnt duidelijk: *"Voorlopige oefenfeedback door lokale AI op dit apparaat — je docent stelt je definitieve beoordeling vast."*
- **Verplichte docentgoedkeuring voor formele besluiten:** De SQLite-tabel `llm_evaluations` dwingt `human_approved = 0` af totdat een ingelogde docent bevestigt of bijstelt; IFTTT-regel `R12` controleert expliciet `teacher_approved == true`.
- **Recht op inzage en verwijdering:** Via één knop in Docentbeheer kunnen alle lokale gegevens en spraakopnames van een student na afloop van het schooljaar direct worden gewist (`ON DELETE CASCADE`).

<!-- PAGEBREAK -->

## 8. Simpel Curriculum (4 Blokken) vs. Volledig Portfolio-profiel

Om het programma laagdrempelig en glashelder te houden voor zowel studenten als docenten ondersteunt de applicatie via `users.curriculum_mode` twee weergavestanden op exact dezelfde SQLite-database:

- **`simple` (Standaard — Simpel Curriculum in 4 blokken):** Rustige leerlijn met alleen de 4 essentiële kernblokken per niveau. Ideaal om snel, simpel en effectief te starten na de nulmeting.
- **`full` (Volledig Portfolio-profiel):** Schakelt alle 32 oorspronkelijke portfolio-onderdelen (inclusief boekopdrachten, extra basismodules en collocaties) open voor opleidingen die het uitgebreide traject draaien.

### 8.1 Overzicht van de 4 kernblokken per niveau (Simpel vs. Volledig)

| Blok (simple_pillar) | A2 Starters | B1 Apprentice | B2 Mastery | C1 Perfectionist |
|---|---|---|---|---|
| **Blok 1: Woordenschat & Grammatica** | **Simpel:** `a2_vocab`, `a2_grammar`<br/>*+ Volledig:* `a2_numbers`, `a2_spelling`, `a2_timetelling` | **Simpel:** `b1_vocab`, `b1_grammar`<br/>*+ Volledig:* `b1_spelling` | **Simpel:** `b2_vocab`, `b2_grammar_p1`, `b2_grammar_p2` | **Simpel:** `c1_vocab`, `c1_grammar`<br/>*+ Volledig:* `c1_collocations` |
| **Blok 2: Lezen & Luisteren** | **Simpel:** `a2_skills` (8 ERK units + MP3)<br/>*+ Volledig:* `a2_book1` | **Simpel:** `b1_skills` (10 ERK units + MP3)<br/>*+ Volledig:* `b1_book1` | **Simpel:** `b2_skills` (10 ERK units + 2 deeltoetsen)<br/>*+ Volledig:* `b2_book1` | **Simpel:** `c1_skills` (14 ERK units + 3 deeltoetsen)<br/>*+ Volledig:* `c1_book1` (incl. R10 mondelinge verdediging) |
| **Blok 3: Schrijven & Spreken** | **Simpel:** `a2_introducing` (+ schrijf-/spreekoefening uit ERK) | **Simpel:** `b1_informal_writing` (+ spreekoefening uit ERK)<br/>*+ Volledig:* `b1_book2` | **Simpel:** `b2_formal_writing`, `b2_pechakucha`<br/>*+ Volledig:* `b2_book2` | **Simpel:** `c1_academic_writing_1`, `c1_tedxtalk`<br/>*+ Volledig:* `c1_academic_writing_2`, `c1_book2` |
| **Blok 4: Eindcheck & Doorstroom** | **Afsluitende Toets A2** (4 vaardigheden, gem. ≥ 70%, vloer ≥ 40%) → **B1** | **Afsluitende Toets B1** (4 vaardigheden, gem. ≥ 70%, vloer ≥ 40%) → **B2** | **Afsluitende Toets B2** (4 vaardigheden, gem. ≥ 70%, vloer ≥ 40%) → **C1** | **Afsluitende Toets C1** (4 vaardigheden, gem. ≥ 70%, vloer ≥ 40%) → **C1 Certificaat** |

### 8.2 Hoe de UI beide standen met één SQL-query bedient

```sql
-- Verplichte blokken voor het huidige niveau en profiel van de student:
SELECT m.id, m.title, m.simple_pillar, m.pass_pct,
       COALESCE(MAX(a.score_pct), 0) AS best_score,
       COALESCE(MAX(a.passed), 0)    AS is_passed
FROM curriculum_modules m
LEFT JOIN assessment_attempts a
       ON a.module_id = m.id AND a.enrollment_id = :enrollment_id
WHERE m.level_id = :level_id
  AND (
        (:curriculum_mode = 'simple' AND m.required_in_simple = 1)
     OR (:curriculum_mode = 'full'   AND m.required_in_full   = 1)
      )
GROUP BY m.id
ORDER BY m.simple_pillar ASC, m.sort_order ASC;
```

<!-- PAGEBREAK -->

## 9. Verpakken tot Installeerbaar Windows-bestand (`.exe`)

Het einddoel is één gebruiksvriendelijk Windows-installatiebestand (**`EngelsOpNiveau_Setup_v1.0.exe`**) waarop een docent, student of ICT-beheerder dubbelklikt, zonder ooit Python te hoeven installeren.

### 9.1 De tweestaps Windows-packaging pijplijn

```text
+--------------------------------------------------------------------------+
| STAP 1: PyInstaller (--onedir) -> starter/engels_op_niveau.spec          |
|   Bundelt tot dist\EngelsOpNiveau\ :                                     |
|   - Python 3.12 runtime + FastAPI + pywebview + ReportLab                |
|   - Native DLL's voor llama-cpp-python & faster-whisper                  |
|   - assets/content (2,8 MB) + engels_op_niveau_seed.db (2,3 MB)          |
|   - assets/audio (61 MP3's, 180 MB) + lokale web_dist UI                 |
+------------------------------------+-------------------------------------+
                                     |
                                     v
+--------------------------------------------------------------------------+
| STAP 2: Inno Setup 6 -> starter/setup_engels_op_niveau.iss               |
|   Verpakt alles tot 1 installer: EngelsOpNiveau_Setup_v1.0.exe (~230 MB) |
|   - Plaatst programma alleen-lezen in Program Files (of gebruikersmap)   |
|   - Initialiseert schrijfbare DB in %LOCALAPPDATA%\EngelsOpNiveau\data\  |
|   - Maakt Startmenu- en Bureaubladsnelkoppeling                          |
|   - Ondersteunt stille uitrol via Intune (/VERYSILENT /NORESTART)        |
+--------------------------------------------------------------------------+
```

### 9.2 Waarom de Model Pack-strategie (App ~230 MB + Losse AI-modellen ~2,2 GB)?

Stop een 2–4 GB GGUF-bestand **nooit** rechtstreeks in de PyInstaller `.exe`:

- PyInstaller heeft een 2 GB-limiet op bepaalde archiefstructuren en het compileren/updaten van een 3 GB-installer duurt bij elke kleine tekstwijziging minutenlang.
- **Beste praktijk:** Bouw één compacte **`EngelsOpNiveau_Setup_v1.0.exe` (~230 MB)** met de volledige applicatie, SQLite-database en alle 61 MP3's. Verspreid de grote offline AI-modellen (`Qwen2.5-3B-Instruct-Q4_K_M.gguf` + `faster-whisper-base.en`) via een eenmalige map **`model_pack/`** (of een aparte **`EngelsOpNiveau_ModelPack_v1.0.exe`**) die uitpakt in `%LOCALAPPDATA%\EngelsOpNiveau\models\` (of `C:\ProgramData\EngelsOpNiveau\models\` voor gedeelde klaslaptops).
- **Graceful fallback:** Start de app op een laptop zónder geïnstalleerd GGUF-model? Dan werken de nulmeting (Lezen/Luisteren), alle 874 oefenvragen, alle 61 MP3's, de opname van Spreken en de handmatige docent-rubrics nog steeds 100% probleemloos — alleen de knop *"Voorlopig AI-advies"* meldt rustig dat het lokale Model Pack nog niet aanwezig is.

### 9.3 Exacte bouwcommando's op Windows (PowerShell)

```powershell
# 1. Zorg dat de nieuwste SQLite seed-database is gebouwd
python docs\offline-windows\starter\seed_sqlite_from_content.py `
  --out assets\db\engels_op_niveau_seed.db

# 2. (Optioneel) Bouw de bestaande React-UI uit app/ als lokale web_dist
Push-Location app
npm install
npm run build
Pop-Location
Copy-Item -Recurse -Force app\dist\* assets\web_dist\

# 3. Bouw de standalone Windows-map met PyInstaller (--onedir)
pyinstaller --noconfirm --clean `
  docs\offline-windows\starter\engels_op_niveau.spec

# 4. Test eerst de kale uitvoerbare app direct op je eigen PC
.\dist\EngelsOpNiveau\EngelsOpNiveau.exe

# 5. Compileer de Windows-installer met Inno Setup 6
& "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" `
  docs\offline-windows\starter\setup_engels_op_niveau.iss
# Resultaat: dist_installer\EngelsOpNiveau_Setup_v1.0.exe
```

### 9.4 Uitrol op scholen: Microsoft Intune, SmartScreen & Defender

- **Stille uitrol via Microsoft Intune / SCCM:** Gebruik het standaard Inno Setup-commando (ingebouwd in `setup_engels_op_niveau.iss`):
  `EngelsOpNiveau_Setup_v1.0.exe /VERYSILENT /NORESTART /SUPPRESSMSGBOXES`
- **Geen adminrechten vereist:** Omdat `PrivilegesRequired=lowest` is ingesteld, kunnen studenten de app op eigen BYOD-laptops ook zonder beheerdersrechten in hun gebruikersprofiel installeren.
- **Windows SmartScreen voorkomen:** Een niet-ondertekende `.exe` toont bij het eerste gebruik op Windows een blauwe SmartScreen-waarschuwing (*"Windows heeft uw pc beschermd"*). Vraag bij de ICT-afdeling van je ROC om de `.exe` te laten ondertekenen met het school-Code Signing-certificaat (`signtool.exe`), of laat ICT de SHA-256 hash whitelisten in Microsoft Defender for Endpoint / Intune.
- **UPX uitgeschakeld:** In `engels_op_niveau.spec` staat `upx=False` bewust uit; UPX-compressie veroorzaakt bij Python-apps vaak onterechte antivirusmeldingen.

<!-- PAGEBREAK -->

## 10. Offline Testplan (Vliegtuigmodus), Beheer & Stappenplan

### 10.1 De verplichte Vliegtuigmodus-checklist (vóór uitrol in de klas)

Test de gebouwde `EngelsOpNiveau_Setup_v1.0.exe` altijd op een **schone Windows-laptop (zonder Python geïnstalleerd)** met de **wifi uit / vliegtuigmodus AAN**:

- [ ] **Installatie zonder adminrechten:** Dubbelklik op `EngelsOpNiveau_Setup_v1.0.exe` met een standaard studentenaccount → installatie rondt foutloos af en maakt Startmenu-/bureaubladsnelkoppeling aan.
- [ ] **Database-initialisatie in `%LOCALAPPDATA%`:** Controleer dat `%LOCALAPPDATA%\EngelsOpNiveau\data\engels_op_niveau.db` is aangemaakt en schrijfbaar is (geen `PermissionError`).
- [ ] **Nulmeting 4 vaardigheden end-to-end:**
  - [ ] Lezen: teksten laden scherp; score wordt automatisch berekend.
  - [ ] Luisteren: MP3 speelt zonder internet af via lokale server; na 2× afspelen vergrendelt de speler.
  - [ ] Schrijven: tekstinvoer blokkeert kopiëren/plakken; lokale GGUF LLM levert binnen 20 sec een geldige 0–100 rubric-score (`human_approved = 0`).
  - [ ] Spreken: microfoon neemt WAV op in `recordings/`; `faster-whisper` transcribeert volledig offline zonder downloadpoging.
- [ ] **IFTTT-niveautoewijzing & auditlog:** Controleer in `ifttt_event_log` dat het juiste startniveau (`A2`/`B1`/`B2`/`C1`) is toegewezen én dat een scheef profiel (≥ 30% spreiding) vlag `R07` activeert.
- [ ] **Afgeschermde sleutels (`confidential = 1`):** Controleer dat studenten via de UI nergens de antwoordsleutels van nulmeting, summatieve toetsen of eindtoets kunnen zien.
- [ ] **Simpel vs. Volledig Curriculum:** Wissel in Docentmodus tussen `simple` (4 kernblokken) en `full` (volledig portfolio) en controleer dat de voortgang behouden blijft.
- [ ] **Update-veiligheid:** Installeer `EngelsOpNiveau_Setup_v1.0.exe` nogmaals over een bestaande installatie heen → bestaande studentresultaten in `%LOCALAPPDATA%` blijven 100% intact!
- [ ] **PDF-certificaat & back-up:** Genereer een testcertificaat via regel `R12` en draai een database-back-up in vliegtuigmodus.

### 10.2 Compact Stappenplan: Zo start je vandaag in 5 fasen

| Fase | Richtduur | Concrete werkzaamheden | Klaar wanneer... |
|---|---|---|---|
| **Fase 1: Basis & Database** | Dag 1 (2–3 uur) | Repo klonen, Python 3.12 `.venv` opzetten, `seed_sqlite_from_content.py` en `ifttt_engine.py` uitvoeren. | `engels_op_niveau_seed.db` draait lokaal met alle 1.427 vragen en 12 IFTTT-regels. |
| **Fase 2: Nulmeting & IFTTT-flow** | Dag 2–4 | FastAPI-routes + `pywebview`-venster bouwen voor inloggen, 4-vaardigheden nulmeting en directe niveautoewijzing. | Student doorloopt 4 vaardigheden offline en belandt automatisch in A2/B1/B2/C1. |
| **Fase 3: Simpel 4-blokken Dashboard** | Dag 5–7 | Overzichtsscherm met 4 blokken per niveau, zelfstudie-oefeningen, MP3-speler en docentenschakelaar `simple`/`full`. | Student kan direct oefenen en docent kan pogingen en voortgang inzien. |
| **Fase 4: Offline LLM & Whisper** | Dag 8–10 | `llm_rubric_evaluator.py` koppelen aan `Qwen2.5-3B-Instruct-Q4_K_M.gguf` + `faster-whisper` microfoonopname + docent-akkoordscherm. | Schrijven & Spreken krijgen lokaal rubric-advies met verplichte docentbevestiging. |
| **Fase 5: Windows `.exe` & Pilot** | Dag 11–12 | Bouwen met `engels_op_niveau.spec` + `setup_engels_op_niveau.iss`, vliegtuigmodus-test uitvoeren, testen met 5 mbo-studenten. | `EngelsOpNiveau_Setup_v1.0.exe` installeert en draait foutloos offline op schoollaptops. |

---

*Document gegenereerd en gevalideerd op basis van het 100% rechtenvrije pakket **Engels op Niveau (MBO)** (`CC BY-SA 4.0` / `MIT`). Alle meegeleverde starterscripts en de kant-en-klare SQLite-database bevinden zich in de map `06_Offline_Windows_App_Bouwhandleiding/starter/` in Google Drive én onder `docs/offline-windows/starter/` in de GitHub-repository.*
