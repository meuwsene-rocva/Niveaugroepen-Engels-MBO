import { fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import App from '../App';
import { SelfStudyView } from '../components/selfstudy/SelfStudyView';
import { LEVEL_ORDER, curriculumMeta, selfStudyByLevel } from '../data/loader';
import { STORAGE_KEY } from '../domain/storage';

describe('Engels op Niveau — Full Interactive <App /> Integration Tests', () => {
  describe('Shell Navigation, Role Switcher & Corruption Recovery', () => {
    it('navigates across all 3 views with aria-current and enforces Docent/Student/SLB role permissions', async () => {
      const user = userEvent.setup();
      render(<App />);

      const navPlacement = screen.getByTestId('nav-placement');
      const navPortfolio = screen.getByTestId('nav-portfolio');
      const navSelfStudy = screen.getByTestId('nav-selfstudy');
      const roleSwitcher = screen.getByTestId('role-switcher');

      // Initial view is Placement in docent mode
      expect(navPlacement).toHaveAttribute('aria-current', 'page');
      expect(navPortfolio).not.toHaveAttribute('aria-current');
      expect(roleSwitcher).toHaveValue('docent');
      expect(screen.getByTestId('placement-add-btn')).toBeEnabled();
      expect(screen.getByTestId('placement-csv-export')).toBeEnabled();

      // Switch to SLB (read-only oversight, CSV export stays enabled)
      await user.selectOptions(roleSwitcher, 'slb');
      expect(roleSwitcher).toHaveValue('slb');
      expect(screen.getByTestId('placement-add-btn')).toBeDisabled();
      expect(screen.getByTestId('placement-csv-export')).toBeEnabled();

      // Switch to Student (read-only oversight, CSV export disabled)
      await user.selectOptions(roleSwitcher, 'student');
      expect(screen.getByTestId('placement-add-btn')).toBeDisabled();
      expect(screen.getByTestId('placement-csv-export')).toBeDisabled();

      // Navigate to Portfolio in Student mode
      await user.click(navPortfolio);
      expect(navPortfolio).toHaveAttribute('aria-current', 'page');
      expect(screen.getByTestId('portfolio-weeks-input')).toBeDisabled();
      expect(screen.getByTestId('portfolio-csv-export')).toBeDisabled();
      expect(screen.getByTestId('certificate-print-btn')).toBeEnabled();

      // Switch back to SLB in Portfolio -> SLB CSV export becomes enabled while weeks input stays disabled
      await user.selectOptions(roleSwitcher, 'slb');
      expect(screen.getByTestId('portfolio-csv-export')).toBeEnabled();
      expect(screen.getByTestId('portfolio-weeks-input')).toBeDisabled();

      // Switch back to Docent -> editable again
      await user.selectOptions(roleSwitcher, 'docent');
      expect(screen.getByTestId('portfolio-weeks-input')).toBeEnabled();

      // Navigate to Self-Study
      await user.click(navSelfStudy);
      expect(navSelfStudy).toHaveAttribute('aria-current', 'page');
      expect(screen.getByTestId('selfstudy-level-b1')).toBeInTheDocument();
    });

    it('displays a dismissible amber self-recovery banner when localStorage contains corrupt JSON', async () => {
      const user = userEvent.setup();
      window.localStorage.setItem(STORAGE_KEY, '{corrupt_state');

      render(<App />);

      const alert = screen.getByRole('alert');
      expect(alert).toHaveTextContent(/beschadigd/i);

      await user.click(screen.getByRole('button', { name: /waarschuwing sluiten/i }));
      expect(screen.queryByText(/beschadigd/i)).not.toBeInTheDocument();
    });

    it('recovers safely without crashing when v1 localStorage contains malformed placementStudents or portfolioStudents (DEF-01)', async () => {
      const user = userEvent.setup();
      window.localStorage.setItem(
        STORAGE_KEY,
        JSON.stringify({
          version: 1,
          roleMode: 'docent',
          activePlacementTrackId: 'regulier_b1',
          selectedPortfolioStudentId: null,
          placementStudents: [{ id: 'corrupt1' }],
          portfolioStudents: [{ id: 'corrupt2', name: 'Bad', levelId: 'z9' }],
          selfStudyProgress: { flashcardMastery: {}, quizResults: {}, listeningCompleted: {} },
        }),
      );

      render(<App />);

      const alert = screen.getByRole('alert');
      expect(alert).toHaveTextContent(/ongeldig formaat/i);
      expect(screen.getByTestId('placement-row-plc_demo_sanne')).toBeInTheDocument();

      await user.click(screen.getByTestId('nav-portfolio'));
      expect(screen.getByTestId('portfolio-student-select')).toHaveValue('port_b1_milan');
    });
  });

  describe('View 1 — Niveaumeting Editing, Validation, Override & 1-Click Enroll', () => {
    it('validates out-of-range scores, applies manual override, and enrolls student into View 2 Portfolio', async () => {
      const user = userEvent.setup();
      render(<App />);

      const sanneRow = screen.getByTestId('placement-row-plc_demo_sanne');
      expect(within(sanneRow).getByText('69,75%')).toBeInTheDocument();
      expect(within(sanneRow).getByText('Grensgeval')).toBeInTheDocument();

      const daanRow = screen.getByTestId('placement-row-plc_demo_daan');
      expect(within(daanRow).getByText('Scheef profiel')).toBeInTheDocument();

      // Enter invalid score 105 in Sanne's Reading input -> inline role="alert" without corrupting stored mean
      const readingInput = within(sanneRow).getByLabelText(/lezen/i);
      fireEvent.change(readingInput, { target: { value: '105' } });

      const rowAlert = within(sanneRow).getByRole('alert');
      expect(rowAlert).toHaveTextContent(/tussen 0 en 100/i);
      // Previously valid mean remains intact (105 is NOT saved)
      expect(within(sanneRow).getByText('69,75%')).toBeInTheDocument();

      // Clearing Reading input keeps row strictly Incompleet (3/4) — NEVER coerced to 0%
      fireEvent.change(readingInput, { target: { value: '' } });
      expect(within(sanneRow).getByText('Incompleet (3/4)')).toBeInTheDocument();

      // Restore valid score 70
      fireEvent.change(readingInput, { target: { value: '70' } });
      expect(within(sanneRow).queryByRole('alert')).not.toBeInTheDocument();
      expect(within(sanneRow).getByText('69,75%')).toBeInTheDocument();

      // Apply manual override B2 on Sanne
      const overrideSelect = screen.getByTestId('placement-override-plc_demo_sanne');
      await user.selectOptions(overrideSelect, 'B2');
      expect(overrideSelect).toHaveValue('B2');
      expect(within(sanneRow).getByText('Handmatig')).toBeInTheDocument();

      // Click 1-click Enroll -> switches to Portfolio and selects Sanne at B2
      await user.click(screen.getByTestId('placement-enroll-plc_demo_sanne'));

      expect(screen.getByTestId('nav-portfolio')).toHaveAttribute('aria-current', 'page');
      const studentSelect = screen.getByTestId('portfolio-student-select') as HTMLSelectElement;
      expect(studentSelect.value).toBe('port_plc_demo_sanne');
      expect(studentSelect.selectedOptions[0].textContent).toContain('Sanne de Vries');
      expect(studentSelect.selectedOptions[0].textContent).toContain('B2');
      expect(screen.getByTestId('portfolio-item-b2_pechakucha')).toBeInTheDocument();
    });

    it('renders descriptive track subtitle without polluting row text with unplaced CEFR levels', async () => {
      const user = userEvent.setup();
      render(<App />);

      const sanneRow = screen.getByTestId('placement-row-plc_demo_sanne');
      expect(within(sanneRow).getByText('Regulier traject')).toBeInTheDocument();
      expect(within(sanneRow).queryByText('A2 / B1 / B2')).not.toBeInTheDocument();

      const trackSelect = within(sanneRow).getByLabelText(/niveaumeting track voor/i);
      await user.selectOptions(trackSelect, 'hoog_b2');
      expect(within(sanneRow).getByText('Hoog / tweetalig')).toBeInTheDocument();
      expect(within(sanneRow).queryByText('B1 / B2 / C1')).not.toBeInTheDocument();
    });
  });

  describe('View 2 — Taalportfolio Weeks Gate, Rubric Modal, Final Exam Floor & C1 Oral Defence', () => {
    it('enforces weeks gate, scores via 100p RubricModal, updates Final Exam 40% floor live, and gates C1 Book 1', async () => {
      const user = userEvent.setup();
      render(<App />);

      await user.click(screen.getByTestId('nav-portfolio'));

      // Default selected student is Milan van Dijk (B1, 12 weeks, 6/7 items passed, b1_book2 open)
      const studentSelect = screen.getByTestId('portfolio-student-select');
      expect(studentSelect).toHaveValue('port_b1_milan');

      // Open 100p RubricModal on b1_informal_writing and save a complete scoring
      await user.click(screen.getByTestId('rubric-modal-open-b1_informal_writing'));
      const dialog = screen.getByRole('dialog');
      const saveBtn = within(dialog).getByTestId('rubric-save-btn');
      expect(saveBtn).toBeDisabled();

      // Select top band (index 0) on all 5 criteria of b1_informal_writing
      for (let cIdx = 0; cIdx < 5; cIdx += 1) {
        await user.click(within(dialog).getByTestId(`rubric-band-${cIdx}-0`));
      }
      expect(saveBtn).toBeEnabled();
      await user.click(saveBtn);
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();

      // Also score open item b1_book2 via its 100p RubricModal so all 7/7 B1 items pass!
      await user.click(screen.getByTestId('rubric-modal-open-b1_book2'));
      const book2Dialog = screen.getByRole('dialog');
      for (let cIdx = 0; cIdx < 5; cIdx += 1) {
        await user.click(within(book2Dialog).getByTestId(`rubric-band-${cIdx}-0`));
      }
      await user.click(within(book2Dialog).getByTestId('rubric-save-btn'));
      expect(screen.getByTestId('portfolio-item-b1_book2')).toHaveAttribute('data-passed', 'true');

      // Now all 7/7 items passed and weeks = 12 -> Gate 1 eligible!
      const progressionBadge = screen.getByTestId('progression-status-badge');
      expect(progressionBadge).toHaveAttribute('data-eligible', 'true');

      // Drop weeks to 9 -> immediately blocks Gate 1 eligibility!
      const weeksInput = screen.getByTestId('portfolio-weeks-input');
      fireEvent.change(weeksInput, { target: { value: '9' } });
      expect(progressionBadge).toHaveAttribute('data-eligible', 'false');
      expect(progressionBadge).toHaveAttribute('data-can-promote', 'false');

      // Raise weeks to 10 -> Gate 1 eligible again!
      fireEvent.change(weeksInput, { target: { value: '10' } });
      expect(progressionBadge).toHaveAttribute('data-eligible', 'true');

      // Final Exam 40% floor test: 90 / 90 / 90 / 35 -> avg 76.25% but FAILS floor!
      fireEvent.change(screen.getByTestId('final-exam-skill-reading'), { target: { value: '90' } });
      fireEvent.change(screen.getByTestId('final-exam-skill-listening'), { target: { value: '90' } });
      fireEvent.change(screen.getByTestId('final-exam-skill-speaking'), { target: { value: '90' } });
      fireEvent.change(screen.getByTestId('final-exam-skill-writing'), { target: { value: '35' } });

      expect(screen.getAllByText(/ondergrens.*40%/i).length).toBeGreaterThan(0);
      expect(progressionBadge).toHaveAttribute('data-can-promote', 'false');

      // Compensation pass test: 85 / 80 / 75 / 40 -> avg 70% & min 40% inclusive -> PASSES & ready to promote!
      fireEvent.change(screen.getByTestId('final-exam-skill-reading'), { target: { value: '85' } });
      fireEvent.change(screen.getByTestId('final-exam-skill-listening'), { target: { value: '80' } });
      fireEvent.change(screen.getByTestId('final-exam-skill-speaking'), { target: { value: '75' } });
      fireEvent.change(screen.getByTestId('final-exam-skill-writing'), { target: { value: '40' } });

      expect(progressionBadge).toHaveAttribute('data-can-promote', 'true');

      // 1-click promote Milan from B1 -> B2 (resets weeksOnLevel to 0 and initializes fresh B2 portfolio items)
      await user.click(screen.getByRole('button', { name: /doorstromen naar b2/i }));
      expect((studentSelect as HTMLSelectElement).selectedOptions[0].textContent).toContain('B2');
      expect(screen.getByTestId('portfolio-weeks-input')).toHaveValue(0);
      expect(screen.getByTestId('portfolio-item-b2_pechakucha')).toBeInTheDocument();

      // Switch to C1 student Noah Hendriks -> verify c1_book1 oral defence gate
      await user.selectOptions(studentSelect, 'port_c1_noah');
      const c1Book1Card = screen.getByTestId('portfolio-item-c1_book1');
      expect(c1Book1Card).toHaveAttribute('data-passed', 'false');

      const defenceCheckbox = screen.getByTestId('c1-book1-oral-defence-checkbox');
      expect(defenceCheckbox).not.toBeChecked();

      await user.click(defenceCheckbox);
      expect(defenceCheckbox).toBeChecked();
      expect(c1Book1Card).toHaveAttribute('data-passed', 'true');

      // Safe 2-step Wis gegevens + 1-click Democohort laden restore
      await user.click(screen.getByRole('button', { name: /wis gegevens/i }));
      await user.click(screen.getByRole('button', { name: /bevestig wissen/i }));
      expect(screen.getByTestId('portfolio-student-select')).toBeDisabled();

      await user.click(screen.getByRole('button', { name: /democohort laden/i }));
      expect(screen.getByTestId('portfolio-student-select')).toBeEnabled();
      expect(screen.getByTestId('portfolio-student-select')).toHaveValue('port_b1_milan');
    });

    it('shows only Wacht op verdediging and NOT Max. 4 pogingen bereikt when c1_book1 passes on attempt 4 without oral defence (DEF-04)', async () => {
      const user = userEvent.setup();
      render(<App />);

      await user.click(screen.getByTestId('nav-portfolio'));

      // Create a fresh C1 student so c1_book1 starts with 0 attempts
      await user.click(screen.getByRole('button', { name: /\+ nieuwe student/i }));
      await user.type(screen.getByLabelText(/naam student/i), 'C1 Verdediging Test');
      await user.selectOptions(screen.getByLabelText(/erk-niveau/i), 'c1');
      await user.click(screen.getByRole('button', { name: /student toevoegen/i }));

      const c1Book1Card = screen.getByTestId('portfolio-item-c1_book1');
      const scoreInput = within(c1Book1Card).getByLabelText(/nieuwe score voor/i);
      const addAttemptBtn = within(c1Book1Card).getByRole('button', { name: /poging toevoegen/i });

      // Record 4 attempts: 55, 60, 64, 82 (passes written on attempt 4, oral defence unchecked)
      for (const score of ['55', '60', '64', '82']) {
        fireEvent.change(scoreInput, { target: { value: score } });
        await user.click(addAttemptBtn);
      }

      expect(c1Book1Card).toHaveAttribute('data-passed', 'false');
      expect(within(c1Book1Card).getByText('Wacht op verdediging')).toBeInTheDocument();
      expect(
        within(c1Book1Card).queryByText(/Max\. 4 pogingen bereikt/i),
      ).not.toBeInTheDocument();

      // Remove attempt 4 (82%) and record a failing 4th attempt (68%) -> red escalation banner MUST appear
      await user.click(within(c1Book1Card).getByLabelText(/verwijder poging 4/i));
      fireEvent.change(scoreInput, { target: { value: '68' } });
      await user.click(addAttemptBtn);
      expect(
        within(c1Book1Card).getByText(/Max\. 4 pogingen bereikt — overleg docent\/SLB'er/i),
      ).toBeInTheDocument();
    });

    it('live-saves subtests (Mode A) while keeping typed values visible and renders formal MBO progression labels with inline blockers', async () => {
      const user = userEvent.setup();
      render(<App />);

      await user.click(screen.getByTestId('nav-portfolio'));

      await user.click(screen.getByRole('button', { name: /\+ nieuwe student/i }));
      fireEvent.change(screen.getByLabelText(/naam student/i), {
        target: { value: 'LiveSave B1' },
      });
      await user.selectOptions(screen.getByLabelText(/erk-niveau/i), 'b1');
      await user.click(screen.getByRole('button', { name: /student toevoegen/i }));

      fireEvent.change(screen.getByTestId('portfolio-weeks-input'), { target: { value: '8' } });

      const badge = screen.getByTestId('progression-status-badge');
      expect(badge).toHaveTextContent(
        'Geblokkeerd — nog niet toelaatbaar (minimaal 10 weken)',
      );
      expect(badge.parentElement).toHaveTextContent(/Blokkade:/i);
      expect(badge.parentElement).toHaveTextContent(/10 weken/i);

      // Mode A: b1_vocab 2-of-3 rule live-save keeps typed value visible in input
      const vocabCard = screen.getByTestId('portfolio-item-b1_vocab');
      const vocabInputs = Array.from(
        vocabCard.querySelectorAll('input[type="number"]'),
      ) as HTMLInputElement[];
      expect(vocabInputs).toHaveLength(3);

      fireEvent.change(vocabInputs[0], { target: { value: '78' } });
      fireEvent.change(vocabInputs[1], { target: { value: '62' } });
      fireEvent.change(vocabInputs[2], { target: { value: '69' } });
      expect(vocabInputs[0].value).toBe('78');
      expect(vocabCard).toHaveAttribute('data-passed', 'false');

      // Updating active slot 3 from 69 -> 78 flips item to passed immediately without button click
      fireEvent.change(vocabInputs[2], { target: { value: '78' } });
      expect(vocabCard).toHaveAttribute('data-passed', 'true');

      // Clicking 'Poging toevoegen' on subtest 1 opens blank P2 slot while keeping P1 pill intact
      const addBtns = within(vocabCard).getAllByRole('button', { name: /poging toevoegen/i });
      await user.click(addBtns[0]);
      expect(vocabInputs[0].value).toBe('');
      fireEvent.change(vocabInputs[0], { target: { value: '85' } });
      expect(within(vocabCard).getAllByText(/P1: 78%/i)).toHaveLength(2);
      expect(within(vocabCard).getByText(/P2: 85%/i)).toBeInTheDocument();

      // Verify formal MBO labels on Gate 1 portfolio-incomplete & Final Exam failures (no informal 'Gezakt')
      fireEvent.change(screen.getByTestId('portfolio-weeks-input'), { target: { value: '10' } });
      expect(badge).toHaveTextContent(
        'Geblokkeerd — nog niet toelaatbaar (portfolio onvolledig)',
      );

      fireEvent.change(screen.getByTestId('final-exam-skill-reading'), { target: { value: '90' } });
      fireEvent.change(screen.getByTestId('final-exam-skill-listening'), { target: { value: '90' } });
      fireEvent.change(screen.getByTestId('final-exam-skill-speaking'), { target: { value: '90' } });
      fireEvent.change(screen.getByTestId('final-exam-skill-writing'), { target: { value: '35' } });
      expect(badge).toHaveTextContent(
        'Afsluitende Toets niet behaald — ondergrens 40% geschonden',
      );
      expect(screen.queryByText('Gezakt')).not.toBeInTheDocument();
      expect(screen.getByText('Niet behaald')).toBeInTheDocument();

      fireEvent.change(screen.getByTestId('final-exam-skill-reading'), { target: { value: '70' } });
      fireEvent.change(screen.getByTestId('final-exam-skill-listening'), { target: { value: '70' } });
      fireEvent.change(screen.getByTestId('final-exam-skill-speaking'), { target: { value: '70' } });
      fireEvent.change(screen.getByTestId('final-exam-skill-writing'), { target: { value: '69' } });
      expect(badge).toHaveTextContent(
        'Afsluitende Toets niet behaald — gemiddelde onder 70%',
      );
    });

    it('live-saves weighted rubrics (Mode B) and single-score/oral-defence (Mode C) and hides numeric inputs in read-only modes', async () => {
      const user = userEvent.setup();
      render(<App />);

      await user.click(screen.getByTestId('nav-portfolio'));

      // Mode B (Weighted Rubrics) live-save on fresh B2 student
      await user.click(screen.getByRole('button', { name: /\+ nieuwe student/i }));
      fireEvent.change(screen.getByLabelText(/naam student/i), {
        target: { value: 'LiveSave B2' },
      });
      await user.selectOptions(screen.getByLabelText(/erk-niveau/i), 'b2');
      await user.click(screen.getByRole('button', { name: /student toevoegen/i }));

      const pkCard = screen.getByTestId('portfolio-item-b2_pechakucha');
      const pkInputs = Array.from(
        pkCard.querySelectorAll('input[type="number"]'),
      ) as HTMLInputElement[];
      expect(pkInputs).toHaveLength(2);

      // Script 100% (20%) + Live 60% (80%) = 68% -> FAIL immediately on live-save
      fireEvent.change(pkInputs[0], { target: { value: '100' } });
      fireEvent.change(pkInputs[1], { target: { value: '60' } });
      expect(pkCard).toHaveAttribute('data-passed', 'false');
      expect(pkCard).toHaveTextContent('68%');

      // Overwrite to Script 70% + Live 70% = 70% -> PASS immediately on live-save
      fireEvent.change(pkInputs[0], { target: { value: '70' } });
      fireEvent.change(pkInputs[1], { target: { value: '70' } });
      expect(pkCard).toHaveAttribute('data-passed', 'true');

      // Mode C (Single-score + Oral Defence) live-save on fresh C1 student
      await user.click(screen.getByRole('button', { name: /\+ nieuwe student/i }));
      fireEvent.change(screen.getByLabelText(/naam student/i), {
        target: { value: 'LiveSave C1' },
      });
      await user.selectOptions(screen.getByLabelText(/erk-niveau/i), 'c1');
      await user.click(screen.getByRole('button', { name: /student toevoegen/i }));

      const c1Book1Card = screen.getByTestId('portfolio-item-c1_book1');
      const c1ScoreInput = within(c1Book1Card).getByLabelText(/nieuwe score voor/i);
      fireEvent.change(c1ScoreInput, { target: { value: '82' } });
      expect(c1Book1Card).toHaveAttribute('data-passed', 'false');
      expect(within(c1Book1Card).getByText('Wacht op verdediging')).toBeInTheDocument();

      await user.click(screen.getByTestId('c1-book1-oral-defence-checkbox'));
      expect(c1Book1Card).toHaveAttribute('data-passed', 'true');

      // Read-only Student & SLB modes render 0 editable numeric inputs in portfolio item cards
      const roleSwitcher = screen.getByTestId('role-switcher');
      await user.selectOptions(roleSwitcher, 'student');
      expect(c1Book1Card.querySelectorAll('input[type="number"]')).toHaveLength(0);
      await user.selectOptions(roleSwitcher, 'slb');
      expect(c1Book1Card.querySelectorAll('input[type="number"]')).toHaveLength(0);
    });
  });

  describe('View 3 — Zelfstudie Level Switching, Flashcards, Quizzes & Strict Transcript Gate', () => {
    it('defaults to A2, switches cleanly across all 4 live levels (A2–C1), persists flashcard mastery, grades quizzes, and gates listening transcript until post-submit', async () => {
      const user = userEvent.setup();
      render(<App />);

      await user.click(screen.getByTestId('nav-selfstudy'));

      // All 4 levels are live: A2 is active by default and zero levels show pending fallback
      expect(screen.getByTestId('selfstudy-level-a2')).toHaveAttribute('aria-pressed', 'true');
      expect(screen.queryByText(/Binnenkort beschikbaar/i)).not.toBeInTheDocument();

      for (const lvl of LEVEL_ORDER) {
        const levelBtn = screen.getByTestId(`selfstudy-level-${lvl}`);
        expect(within(levelBtn).getByText('Actief')).toBeInTheDocument();
      }

      // Switch cleanly across all 4 live levels (A2 -> B1 -> B2 -> C1) and verify real vocab, grammar, and listening content
      for (const lvl of LEVEL_ORDER) {
        const levelData = selfStudyByLevel[lvl];
        expect(levelData).not.toBeNull();

        const levelBtn = screen.getByTestId(`selfstudy-level-${lvl}`);
        await user.click(levelBtn);
        expect(levelBtn).toHaveAttribute('aria-pressed', 'true');
        expect(screen.queryByText(/Binnenkort beschikbaar/i)).not.toBeInTheDocument();
        expect(screen.getByText(levelData!.title)).toBeInTheDocument();

        // Vocab / Flashcards tab renders real first vocabulary term for this level
        await user.click(screen.getByTestId('selfstudy-tab-flashcards'));
        const flashcardRegion = screen.getByRole('region', { name: 'Interactieve flashcard' });
        const firstWord = levelData!.vocabulary_units[0].words[0].word;
        expect(within(flashcardRegion).getByText(firstWord)).toBeInTheDocument();

        // Grammar / Quizzes tab renders real first grammar topic for this level
        await user.click(screen.getByTestId('selfstudy-tab-quizzes'));
        expect(screen.getByTestId('quiz-submit-btn')).toBeInTheDocument();
        const firstGrammarTopic = levelData!.grammar_units[0].topic;
        expect(screen.getAllByText(firstGrammarTopic).length).toBeGreaterThan(0);

        // Listening tab renders real practice MP3 src and enforces pre-submit transcript gate
        await user.click(screen.getByTestId('selfstudy-tab-listening'));
        const levelAudioEl = screen.getByTestId('listening-audio-player');
        expect(levelAudioEl.tagName.toLowerCase()).toBe('audio');
        expect(levelAudioEl).toHaveAttribute(
          'src',
          levelData!.listening_tracks[0].audio_url,
        );
        expect(screen.getByTestId('listening-transcript-toggle')).toBeDisabled();
        const levelSnippet = levelData!.listening_tracks[0].dialogue[0].text.slice(0, 35);
        expect(screen.queryByText(levelSnippet, { exact: false })).not.toBeInTheDocument();
      }

      // Explicitly switch to B1 and verify flashcard mastery persistence, quiz grading, and listening post-submit transcript reveal
      await user.click(screen.getByTestId('selfstudy-level-b1'));
      expect(screen.getByTestId('selfstudy-level-b1')).toHaveAttribute('aria-pressed', 'true');
      await user.click(screen.getByTestId('selfstudy-tab-flashcards'));

      const flipBtn = screen.getByTestId('flashcard-flip-btn');
      expect(flipBtn).toHaveAttribute('aria-pressed', 'false');
      await user.click(flipBtn);
      expect(flipBtn).toHaveAttribute('aria-pressed', 'true');

      // Mark flashcard mastered -> persisted immediately under engels_op_niveau_state_v1
      await user.click(screen.getByRole('button', { name: /^Beheerst$/i }));
      const persistedAfterCard = JSON.parse(window.localStorage.getItem(STORAGE_KEY) ?? '{}');
      const masteryKeys = Object.keys(persistedAfterCard.selfStudyProgress.flashcardMastery);
      expect(masteryKeys.length).toBeGreaterThan(0);
      expect(masteryKeys.some((key) => key.startsWith('b1:'))).toBe(true);

      // Quizzes tab: empty submit shows alert, answering + submit shows score
      await user.click(screen.getByTestId('selfstudy-tab-quizzes'));
      await user.click(screen.getByTestId('quiz-submit-btn'));
      expect(screen.getByRole('alert')).toHaveTextContent(/minimaal één vraag/i);

      const quizRadios = screen.queryAllByRole('radio');
      if (quizRadios.length > 0) {
        await user.click(quizRadios[0]);
      } else {
        const textInputs = screen.getAllByRole('textbox');
        await user.type(textInputs[0], 'test');
      }
      await user.click(screen.getByTestId('quiz-submit-btn'));
      expect(screen.getByText(/Quizresultaat/i)).toBeInTheDocument();

      // Listening tab: strict pre-submit transcript DOM absence + post-submit reveal
      await user.click(screen.getByTestId('selfstudy-tab-listening'));

      const audioEl = screen.getByTestId('listening-audio-player');
      expect(audioEl.tagName.toLowerCase()).toBe('audio');
      expect(audioEl).toHaveAttribute('src', expect.stringMatching(/^\/audio\/b1\/b1_erk_\d+\.mp3$/));

      const transcriptToggle = screen.getByTestId('listening-transcript-toggle');
      expect(transcriptToggle).toBeDisabled();

      // Dynamically grab first B1 listening track's real dialogue text and assert STRICT DOM absence pre-submit
      const firstTrack = selfStudyByLevel.b1!.listening_tracks[0];
      const realDialogueSnippet = firstTrack.dialogue[0].text.slice(0, 35);
      expect(screen.queryByText(realDialogueSnippet, { exact: false })).not.toBeInTheDocument();

      // Answer first listening question and click quiz-submit-btn
      const listeningRadios = screen.queryAllByRole('radio');
      if (listeningRadios.length > 0) {
        await user.click(listeningRadios[0]);
      } else {
        const inputs = screen.getAllByRole('textbox');
        await user.type(inputs[0], 'sample answer');
      }
      await user.click(screen.getByTestId('quiz-submit-btn'));

      // Transcript toggle must now unlock, still hidden until clicked, then mount dialogue when clicked
      expect(transcriptToggle).toBeEnabled();
      expect(screen.queryByText(realDialogueSnippet, { exact: false })).not.toBeInTheDocument();

      await user.click(transcriptToggle);
      expect(transcriptToggle).toHaveAttribute('aria-expanded', 'true');
      expect(screen.getByText(realDialogueSnippet, { exact: false })).toBeInTheDocument();
    });

    it('renders the pending "Binnenkort beschikbaar" fallback cleanly with zero errors when a level is null', async () => {
      const user = userEvent.setup();
      render(
        <SelfStudyView
          roleMode="docent"
          curriculum={curriculumMeta}
          progress={{ flashcardMastery: {}, quizResults: {}, listeningCompleted: {} }}
          selfStudyByLevel={{
            a2: null,
            b1: selfStudyByLevel.b1,
            b2: selfStudyByLevel.b2,
            c1: selfStudyByLevel.c1,
          }}
          availableLevels={['b1', 'b2', 'c1']}
          onUpdateFlashcardMastery={vi.fn()}
          onRecordQuizResult={vi.fn()}
          onMarkListeningCompleted={vi.fn()}
        />,
      );

      // Defaults to first available level (B1); A2 button shows Binnenkort badge
      const a2Btn = screen.getByTestId('selfstudy-level-a2');
      const b1Btn = screen.getByTestId('selfstudy-level-b1');
      expect(b1Btn).toHaveAttribute('aria-pressed', 'true');
      expect(within(a2Btn).getByText('Binnenkort')).toBeInTheDocument();
      expect(within(b1Btn).getByText('Actief')).toBeInTheDocument();

      // Selecting null level A2 renders clean pending fallback with curriculum preview & CTA back to first available level
      await user.click(a2Btn);
      expect(a2Btn).toHaveAttribute('aria-pressed', 'true');
      expect(screen.getByText(/Binnenkort beschikbaar/i)).toBeInTheDocument();
      expect(
        screen.getByText(/Zelfstudiemateriaal voor A2 \(Starters\) is in voorbereiding/i),
      ).toBeInTheDocument();
      expect(screen.queryByTestId('flashcard-flip-btn')).not.toBeInTheDocument();

      // Clicking CTA switches cleanly back to B1 live self-study content
      await user.click(screen.getByRole('button', { name: /Oefen op B1 — Apprentice/i }));
      expect(b1Btn).toHaveAttribute('aria-pressed', 'true');
      expect(screen.queryByText(/Binnenkort beschikbaar/i)).not.toBeInTheDocument();
      expect(screen.getByTestId('flashcard-flip-btn')).toBeInTheDocument();
    });
  });
});
