# Module 25 — Voice Ask the Match (Bonus)

**Status:** `APPROVED` (commit `97430ed`)  
**Target Date:** Dec 25, 2026 *(optional bonus module)*  

## 1. Objective
Add optional browser-native voice input (`SpeechRecognition` / `webkitSpeechRecognition`) and optional text-to-speech playback (`SpeechSynthesis`) to the existing M17 `AskTheMatchPanel`, reusing the exact M12 `POST /api/matches/{matchId}/ask` contract — with **zero backend modifications**, **zero new dependencies**, and **full text-only fallback**.

## 2. Files Created & Modified
- **Created:**
  - `frontend/src/hooks/useSpeechRecognition.ts`
  - `frontend/src/hooks/useSpeechSynthesis.ts`
  - `frontend/src/components/ai/VoiceAsk.test.tsx`
  - `docs/modules/module-25.md`
- **Modified:**
  - `frontend/src/components/ai/AskQuestionForm.tsx` (explicit `Voice` / `Stop Mic` button, interim preview, editable final transcript, discard control, 300-char trim notice, unsupported/denied/error states, privacy note)
  - `frontend/src/components/ai/AskAnswer.tsx` (`Read Answer Aloud` / `Stop Speech` buttons strictly when `verified && supported`)
  - `frontend/src/components/ai/AskTheMatchPanel.tsx` (passes `matchId` for cleanup on match switch)
  - `frontend/src/layouts/AppShell.tsx` (footer updated to Module 25)
  - `PROGRESS.md`, `CHANGELOG.md`, `REQUIREMENTS_TRACEABILITY.md`, `docs/modules/module-24.md`
- **Backend changes:** **None** (`ZERO_BACKEND_MODIFICATIONS`).
- **New npm dependencies:** **None** (`ZERO_NEW_DEPS`).

## 3. Privacy, Accessibility & Browser Compatibility
- **Explicit consent only:** Microphone activates ONLY on clicking **Voice**; TTS speaks ONLY on clicking **Read Answer Aloud**.
- **Zero persistence:** No audio recording, no uploads, no transcript persistence in `localStorage`, IndexedDB, caches, or logs.
- **Honest remote-processing notice:** UI explicitly notes that browser speech recognition may use remote services depending on the browser vendor.
- **Cleanup guarantees:** Active recognition aborts and active speech cancels on `Stop`, match switch, or unmount.
- **Browser support:** `SpeechRecognition` is broadly available in Chromium/Edge (`webkitSpeechRecognition` prefix) and partial/absent in Firefox/other browsers, where text entry remains cleanly available with an honest unsupported notice.

## 4. Verification Results (Honest Status Breakdown)
| Check | Status | Result |
|---|---|---|
| `npm run typecheck` | **PASS** | `tsc --noEmit` — 0 errors |
| `npm test -- --run` (Vitest) | **PASS** | **9/9 files, 58/58 tests passed** (`4.27s`) |
| `npm run build` + `dist/` secret scan | **PASS** | Clean (`DIST_SECRET_SCAN_CLEAN`) |
| Live microphone hardware / real browser speech engine | **NOT EXECUTED** | Automated tests use deterministic mocked Web Speech APIs |
| Docker / live PostgreSQL 16 verification | **BLOCKED** | Docker Desktop daemon not running (`backend/` untouched in M25) |
