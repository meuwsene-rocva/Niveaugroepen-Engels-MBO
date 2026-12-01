# Engels op Niveau — MBO Niveaugroepenpakket (A2–C1)

Een **100% eigen, rechtenvrij en MBO-breed inzetbaar 3-in-1 onderwijspakket** voor het organiseren en geven van Engels in niveaugroepen op **ERK-niveau A2, B1, B2 en C1**.

## Wat zit er in dit pakket?

Vanuit één centrale bron (`content/` in Markdown en JSON) genereert deze repository automatisch drie volledig synchrone oplevervormen:

1. **Documentbundels (`dist/docs/`)** — Publicatieklare **PDF's** en bewerkbare **DOCX-bestanden**:
   - **Algemeen:** Studiehandleiding (MBO-breed), Docentenhandleiding, Sjabloon Beroepsspecifiek Engels.
   - **Niveaumeting:** Complete 4-weekse instaptoets (Track Regulier B1 & Track Hoog/Tweetalig B2) met studentenboekjes, docentenhandleidingen, antwoordsleutels, rubrics en **eigen MP3-luisterbestanden**.
   - **Niveaupakketten A2, B1, B2 en C1:** Curriculumoverzicht, Studentenbundel, Beoordelingsboekje met rubrics, en een gescheiden Docenten- & Toetsmap.
2. **Canvas-importpakketten (`dist/canvas/`)** — Kant-en-klare **Common Cartridge (`.imscc`)** pakketten met modules, pagina's, opdrachten, rubrics en QTI 1.2 toetsen.
3. **`Niveaugroepen Tool` (`app/`)** — Interactieve webapplicatie voor:
   - Verwerking van de 4-weekse niveaumeting (automatisch plaatsingsadvies op basis van de 50%/70%-regel).
   - Digitaal Taalportfolio & Voortgangsdashboard voor student, docent en SLB'er.
   - Zelfstudie-oefeningen (vocabulaire, grammatica en luisteren met directe feedback).

## Repository-structuur

```text
Niveaugroepen-Engels-MBO/
├── content/
│   ├── curriculum_meta.json   # Overkoepelend datamodel (A2–C1, cesuren, exameneisen, ERK)
│   ├── schema/                # JSON-schema's voor automatische kwaliteitsvalidatie
│   ├── algemeen/              # Studiehandleiding, Docentenhandleiding, Sjabloon Beroepsspecifiek
│   ├── niveaumeting/          # 4-weekse instaptoets (Regulier B1 & Hoog/Tweetalig B2)
│   ├── a2/                    # Niveaupakket A2 (Starters)
│   ├── b1/                    # Niveaupakket B1 (Apprentice)
│   ├── b2/                    # Niveaupakket B2 (Mastery)
│   └── c1/                    # Niveaupakket C1 (Perfectionist)
├── scripts/
│   ├── validate_content.py    # Valideert structuur, rubrics (100p), sleutels en schema's
│   ├── build_audio.py         # Genereert multi-voice MP3-luisterbestanden
│   ├── build_docs.py          # Genereert PDF- en DOCX-bundels
│   ├── build_canvas.py        # Genereert Canvas .imscc + QTI 1.2 importpakketten
│   └── build_all.py           # Voert validatie en alle build-pipelines uit
├── app/                       # Niveaugroepen Tool (webapp)
└── dist/                      # Gegenereerde eindproducten (PDF, DOCX, MP3, IMSCC)
```

## Zelf bouwen

Installeer de benodigde Python-pakketten (en `ffmpeg` voor MP3-audio):

```bash
pip install -r requirements.txt
python3 scripts/validate_content.py
python3 scripts/build_all.py
```

Of draai individuele stappen:

```bash
python3 scripts/build_audio.py
python3 scripts/build_docs.py
python3 scripts/build_canvas.py
```

## Licentie

Dit project is **100% eigen en rechtenvrij** opgebouwd met een duidelijke scheiding tussen lesmateriaal en software:

- **Lesmateriaal, teksten, toetsen, rubrics & audio (`content/`, `dist/docs/`, `dist/audio/`, `dist/canvas/`):** gelicentieerd onder **Creative Commons Naamsvermelding-GelijkDelen 4.0 Internationaal (CC BY-SA 4.0)** — zie [`LICENSE-CONTENT.md`](LICENSE-CONTENT.md).
- **Software, build-scripts & `Niveaugroepen Tool` (`scripts/`, `app/`):** gelicentieerd onder de **MIT-licentie** — zie [`LICENSE-CODE.md`](LICENSE-CODE.md).
