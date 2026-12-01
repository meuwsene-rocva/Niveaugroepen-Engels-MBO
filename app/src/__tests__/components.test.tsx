import { fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import App from '../App';
import { selfStudyByLevel } from '../data/loader';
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
  });

  describe('View 3 — Zelfstudie Level Switching, Flashcards, Quizzes & Strict Transcript Gate', () => {
    it('switches levels cleanly, persists flashcard mastery, grades quizzes, and gates listening transcript until post-submit', async () => {
      const user = userEvent.setup();
      render(<App />);

      await user.click(screen.getByTestId('nav-selfstudy'));

      // B1 is active by default; A2 renders pending fallback with zero errors
      expect(screen.getByTestId('selfstudy-level-b1')).toHaveAttribute('aria-pressed', 'true');
      await user.click(screen.getByTestId('selfstudy-level-a2'));
      expect(screen.getByText(/Binnenkort beschikbaar/i)).toBeInTheDocument();

      // Switch back to B1
      await user.click(screen.getByTestId('selfstudy-level-b1'));
      const flipBtn = screen.getByTestId('flashcard-flip-btn');
      expect(flipBtn).toHaveAttribute('aria-pressed', 'false');
      await user.click(flipBtn);
      expect(flipBtn).toHaveAttribute('aria-pressed', 'true');

      // Mark flashcard mastered -> persisted immediately under engels_op_niveau_state_v1
      await user.click(screen.getByRole('button', { name: /^Beheerst$/i }));
      const persistedAfterCard = JSON.parse(window.localStorage.getItem(STORAGE_KEY) ?? '{}');
      expect(Object.keys(persistedAfterCard.selfStudyProgress.flashcardMastery).length).toBeGreaterThan(0);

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
  });
});
