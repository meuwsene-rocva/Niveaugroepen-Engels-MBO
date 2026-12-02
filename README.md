# Engels op Niveau — MBO Niveaugroepenpakket (A2–C1)

Een **100% eigen, rechtenvrij en MBO-breed inzetbaar 3-in-1 onderwijspakket** voor het organiseren, doceren en toetsen van Engels in niveaugroepen op **ERK-niveau A2, B1, B2 en C1** (MBO niveau 2, 3, 4, keuzedelen en tweetalig mbo).

## Overzicht van het pakket

Vanuit één centrale bron (`content/` in Markdown en modulair JSON) genereert deze repository automatisch drie volledig synchrone oplevervormen:

| Onderdeel | Aantal | Inhoud & kwaliteitsborging |
|---|---|---|
| **Documentbundels** (`dist/docs/`) | **27 PDF + 27 DOCX** | 3× Deel 0 (Algemeen), 4× Niveaumeting (Regulier B1 & Hoog/Tweetalig B2) en 5 bundels per niveau A2–C1 (`Curriculum Overzicht`, `Studentenbundel`, `Beoordelingsboekje`, `Docenten- & Toetsmap`, `Afsluitende Toets Student`). Studentenbundels bevatten gegarandeerd geen antwoordsleutels of transcripten. |
| **Luisteraudio** (`dist/audio/`) | **61 MP3-bestanden** | Eigen multi-voice luisterfragmenten en dictees (4 Niveaumeting, 11 A2, 13 B1, 14 B2, 19 C1). Precies **42 zelfstudietracks** (8 A2, 10 B1, 10 B2, 14 C1) worden veilig gekoppeld aan de webapp; toets-, deeltoets-, dictee- en niveaumeting-audio blijft afgeschermd voor docenten. |
| **Canvas-pakketten** (`dist/canvas/`) | **5 `.imscc`-pakketten** | Common Cartridge 1.1 importpakketten (`00_Niveaumeting_Engels_MBO.imscc` t/m `04_Niveau_C1_Perfectionist.imscc`) met 7 modules per niveau, QTI 1.2 toetsen, 100-punts rubrics en ingesloten MP3-audio. Alle docentpagina's en summatieve toetsen staan standaard op *ongepubliceerd*. |
| **`Niveaugroepen Tool`** (`app/`) | **3-in-1 webapp** | React + TypeScript + Tailwind + Vite webapplicatie voor Niveaumeting, Digitaal Taalportfolio (A2–C1) en interactieve Zelfstudie (A2–C1), inclusief rolweergave voor Docent, Student en SLB'er. |

## Deel 0, 4-weekse Niveaumeting & vier ERK-niveaus

### Deel 0 — Algemeen & beroepsspecifiek (`content/algemeen/`)
- **Studiehandleiding Engels op Niveau** (`01_Studiehandleiding_Engels_op_Niveau`): MBO-brede uitleg van niveaugroepen, exameneisen, 10-wekeneis, 70%-cesuur, 40%-ondergrens en AI-bestendig toetsen.
- **Docentenhandleiding Niveaugroepen** (`02_Docentenhandleiding_Niveaugroepen`): Organisatie, roosteropbouw, doorstroomprocedure, toetsafname en LMS-import.
- **Sjabloon Beroepsspecifiek Engels** (`03_Sjabloon_Beroepsspecifiek_Engels`): Invulbaar koppelingsformat voor opleidingsspecifieke beroepstaken en vaktaal.

### 4-weekse Niveaumeting (`content/niveaumeting/`)
- **Track Regulier (meting op B1):** plaatsingsadvies `<50%` → **A2**, `50–69,99%` → **B1**, `≥70%` → **B2**.
- **Track Hoog / Tweetalig (meting op B2):** plaatsingsadvies `<50%` → **B1**, `50–69,99%` → **B2**, `≥70%` → **C1**.
- Complete 4-vaardighedenmeting (Lezen, Luisteren met eigen MP3-audio, Schrijven en Spreken) met studentenboekjes, docentenhandleidingen, antwoordsleutels en 4× 100-punts rubrics.

### Vier complete ERK-niveaupakketten (`content/{a2,b1,b2,c1}/`)

| Niveau | Naam & traject | Instructietaal | Lesopbouw | Kernonderdelen & toetsing |
|---|---|---|---|---|
| **A2** | *Starters* (`A2 → B1`) | **Tweetalig (NL/EN)** — Engelse instructie met directe Nederlandse ondersteuning | 90 min (50 plenair / 40 zelfstandig) | 4 basismodules (*Introducing*, *Numbers*, *Spelling*, *Time-telling*), 15 vocabulaire-units (225 woorden, 3 toetsen), 8 grammatica-onderwerpen + eindtoets, 8 ERK-units (8 MP3's), 1 boekopdracht, 4-vaardigheden eindtoets, 7× 100p rubrics. |
| **B1** | *Apprentice* (`B1 → B2`) | **Engels met NL grammatica-ondersteuning** | 90 min (40 plenair / 50 zelfstandig) | *Spelling Apprentice* (MP3-dictee + mondeling), *Informal Writing* (4 lessen + eindtoets), 15 vocabulaire-units (225 woorden, 3 toetsen), 8 grammatica-onderwerpen + eindtoets, 10 ERK-units (10 MP3's), 2 boekopdrachten, 4-vaardigheden eindtoets, 6× 100p rubrics. |
| **B2** | *Mastery* (`B2 → C1`) | **100% Engels** | 90 min (50 plenair / 40 zelfstandig) | *Pecha Kucha* (20×20s, weging 20%/80%), *Formal Writing* (3 lessen + eindtoets), 10 vocabulaire-units (150 woorden, 2 toetsen), Grammatica P1 (5 Perfect-tijden + eindtoets) & P2 (5 deeltoetsen + verdiepingspakket), 10 ERK-units + 2 deeltoetsen, 2 boekopdrachten (Boek 2 weging 50%/50%), 4-vaardigheden eindtoets, 6× 100p rubrics. |
| **C1** | *Perfectionist* (`C1 → C2`) | **100% Academisch / Professioneel Engels** | 135 min (50 plenair / 85 zelfstandig) | *Academic Writing I & II* (2×4 lessen + eindopdrachten), *Collocations B2 & C1* (2×4 lessen + 2 toetsen), 10 academische vocabulaire-units (150 woorden, 2 toetsen), 4 geavanceerde grammatica-onderwerpen + eindtoets, 14 ERK-units + 3 deeltoetsen, *TEDxTalk* (12 min live), 2 boekopdrachten (Boek 1 incl. verplichte 5-min mondelinge verdediging), 4-vaardigheden eindtoets, 7× 100p rubrics. |

## `Niveaugroepen Tool` (`app/`)

De webapp in `app/` werkt volledig zonder externe backend (opslag lokaal in `localStorage` met JSON back-up/herstel en CSV-uitwisseling) en biedt drie hoofdweergaven:

1. **Niveaumeting-calculator:** berekent het onafgeronde gemiddelde over 4 vaardigheden met de 50%/70%-regel (Regulier B1 en Hoog/Tweetalig B2), signaleert grensgevallen (`48–49,9%` / `68–69,9%`) en scheve profielen, ondersteunt handmatige bijstelling, UTF-8 BOM CSV import/export, printweergave en 1-klik overdracht naar het portfolio.
2. **Digitaal Taalportfolio (A2–C1):** volgt alle 32 portfolio-onderdelen over A2–C1 met **30 geïntegreerde 100-punts rubrics** (4 niveaumeting + 7 A2 + 6 B1 + 6 B2 + 7 C1), bewaakt de **10-wekeneis**, de **70%-cesuur**, het maximum van **4 toetspogingen**, de **40%-ondergrens per vaardigheid** bij de afsluitende toets en de verplichte mondelinge verdediging bij C1 Boek 1, en genereert een printbaar A4-portfoliocertificaat en SLB CSV-export.
3. **Zelfstudie (A2, B1, B2 & C1):** direct gevoed vanuit `content/` via studentveilige JSON-projecties (`app/src/data/generated/`), met EN↔NL flashcards (vocabulaire & collocations), grammatica-, vocabulaire- en leesquizzen met directe uitleg, en **42 MP3-luisteroefeningen** met afgeschermde transcriptweergave tot na het inleveren.

## Repository-structuur

```text
Niveaugroepen-Engels-MBO/
├── content/
│   ├── curriculum_meta.json         # Centraal datamodel (A2–C1, regels, cesuren, exameneisen)
│   ├── schema/                      # JSON-schema's (placement_schema.json, level_schema.json v2)
│   ├── algemeen/                    # Deel 0: Studiehandleiding, Docentenhandleiding, Sjabloon
│   ├── niveaumeting/                # 4-weekse instaptoets (Regulier B1 & Hoog/Tweetalig B2)
│   └── {a2,b1,b2,c1}/               # 9 modulaire JSON-bestanden per niveau:
│       ├── meta.json                #   Niveaumetadata, instructietaal & periodeplanning
│       ├── modules.json             #   Basis-, spreek- en schrijfmodules
│       ├── vocabulary.json          #   Vocabulaire-units, toetsen & collocations (C1)
│       ├── grammar.json             #   Grammatica-units, verdieping & toetsen
│       ├── erk_units.json           #   ERK-vaardigheidsunits & deeltoetsen (B2/C1)
│       ├── books.json               #   Rechtenvrije leeslijst & AI-bestendige boekopdrachten
│       ├── final_test.json          #   Afsluitende 4-vaardighedentoets
│       ├── listening_tracks.json    #   Multi-voice luisterscripts & sprekersconfiguratie
│       └── rubrics.json             #   Alle 100-punts beoordelingsrubrics van het niveau
├── scripts/
│   ├── level_loader.py              # Laadt en voegt de 9 modulaire JSON-bestanden per niveau samen
│   ├── validate_content.py          # Schema-, rubric- (100p), sleutel-, pariteits- & rechtenvalidatie
│   ├── build_audio.py               # Genereert multi-voice MP3-luisterbestanden (met SHA-256 cache)
│   ├── build_docs.py                # Genereert 27 PDF- en 27 DOCX-bundels
│   ├── build_canvas.py              # Genereert 5 Canvas .imscc + QTI 1.2 + Rubrics pakketten
│   ├── build_webapp_data.py         # Exporteert studentveilige JSON naar app/src/data/generated/
│   ├── verify_outputs.py            # Verifieert PDF/DOCX/MP3/IMSCC, volledigheid & anti-datalek
│   └── build_all.py                 # Voert validatie, volledige of gedeeltelijke builds & verificatie uit
├── app/                             # Niveaugroepen Tool (React + TypeScript + Tailwind + Vite)
├── tests/
│   ├── test_pipelines.py            # Unit- en integratietests voor alle Python-pipelines
│   └── e2e/                         # Onafhankelijke black-box E2E-testsuite (Tiers 1–4)
├── dist/
│   ├── docs/                        # 27 PDF- en 27 DOCX-bundels
│   ├── audio/                       # 61 multi-voice MP3-bestanden
│   └── canvas/                      # 5 Canvas Common Cartridge (.imscc) pakketten
├── LICENSE-CONTENT.md               # CC BY-SA 4.0 licentie voor lesmateriaal
└── LICENSE-CODE.md                  # MIT-licentie voor software en scripts
```

## Bouwen, synchroniseren en verifiëren

### 1. Python-pipelines (content, audio, documenten, Canvas & webapp-data)

Installeer de Python-afhankelijkheden (en zorg dat `ffmpeg` en `poppler-utils`/`pdftotext` beschikbaar zijn):

```bash
pip install -r requirements.txt

# 1. Valideer alle content (Deel 0, Niveaumeting, A2, B1, B2 & C1)
python3 scripts/validate_content.py

# 2. Volledige build (validatie -> audio -> PDF/DOCX -> Canvas -> webapp-data -> verificatie)
python3 scripts/build_all.py

# Of gedeeltelijke build voor één niveau (met hergebruik van bestaande MP3's):
python3 scripts/build_all.py --level b1 --skip-existing-audio
python3 scripts/build_all.py --level c1 --skip-audio

# Individuele stappen uitvoeren:
python3 scripts/build_audio.py --skip-existing
python3 scripts/build_docs.py
python3 scripts/build_canvas.py
python3 scripts/build_webapp_data.py
python3 scripts/verify_outputs.py
```

### 2. `Niveaugroepen Tool` webapp (`app/`)

Synchroniseer eerst de studentveilige JSON-bestanden met `python3 scripts/build_webapp_data.py` en werk daarna in `app/`:

```bash
cd app
npm install

# Lokale ontwikkelserver (met veilige praktijk-audio bridge voor de 42 zelfstudietracks)
npm run dev

# TypeScript-controle, Vitest unit-/componenttests en productiebuild
npx tsc --noEmit
npm run test
npm run build
```

De productiebuild in `app/dist/` bundelt alle vier niveaus (A2–C1) en kopieert uitsluitend de 42 zelfstudie-MP3's naar `app/dist/audio/`.

### 3. Tests uitvoeren

```bash
# Python pipeline unit- & integratietests
python3 -m unittest discover -s tests -p "test_pipelines.py" -v

# Onafhankelijke black-box E2E-testsuite (harness zelfcontrole & volledige Tiers 1–4)
python3 tests/e2e/run_e2e.py --self-test
python3 tests/e2e/run_e2e.py --tier all
```

## Licentie

Dit project bestaat uit **100% eigen en rechtenvrij lesmateriaal** met een heldere scheiding tussen onderwijsinhoud en software:

- **Lesmateriaal, teksten, toetsen, rubrics, audio & Canvas-pakketten (`content/`, `dist/docs/`, `dist/audio/`, `dist/canvas/`):** gelicentieerd onder **Creative Commons Naamsvermelding-GelijkDelen 4.0 Internationaal (CC BY-SA 4.0)** — zie [`LICENSE-CONTENT.md`](LICENSE-CONTENT.md).
- **Software, build-scripts, tests & `Niveaugroepen Tool` (`scripts/`, `app/`, `tests/`):** gelicentieerd onder de **MIT-licentie** — zie [`LICENSE-CODE.md`](LICENSE-CODE.md).
