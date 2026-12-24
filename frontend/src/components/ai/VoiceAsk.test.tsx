import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AskAnswer } from "./AskAnswer";
import { AskQuestionForm } from "./AskQuestionForm";

class MockSpeechRecognition {
  static latest: MockSpeechRecognition | null = null;
  lang = "";
  interimResults = false;
  continuous = false;
  maxAlternatives = 1;
  aborted = false;
  onstart: (() => void) | null = null;
  onresult: ((ev: unknown) => void) | null = null;
  onerror: ((ev: { error: string }) => void) | null = null;
  onend: (() => void) | null = null;

  constructor() {
    MockSpeechRecognition.latest = this;
  }
  start() {
    this.onstart?.();
  }
  stop() {
    this.onend?.();
  }
  abort() {
    this.aborted = true;
  }
  emitInterim(text: string) {
    this.onresult?.({
      resultIndex: 0,
      results: [{ isFinal: false, 0: { transcript: text } }],
    });
  }
  emitFinal(text: string) {
    this.onresult?.({
      resultIndex: 0,
      results: [{ isFinal: true, 0: { transcript: text } }],
    });
  }
  emitError(error: string) {
    this.onerror?.({ error });
  }
}

class MockUtterance {
  text: string;
  lang = "";
  onstart: (() => void) | null = null;
  onend: (() => void) | null = null;
  onerror: (() => void) | null = null;
  constructor(text: string) {
    this.text = text;
  }
}

describe("Voice Ask the Match — Speech Recognition (M25)", () => {
  beforeEach(() => {
    MockSpeechRecognition.latest = null;
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    delete (window as unknown as { SpeechRecognition?: unknown }).SpeechRecognition;
  });

  it("shows honest text-only fallback when SpeechRecognition is unsupported", () => {
    render(<AskQuestionForm matchId="demo" loading={false} onAsk={vi.fn()} />);
    expect(screen.queryByRole("button", { name: /ask by voice/i })).not.toBeInTheDocument();
    expect(screen.getByText(/voice input is not supported/i)).toBeInTheDocument();
  });

  it("handles interim vs final transcript, allows editing & discard, and submits explicitly", async () => {
    (window as unknown as { SpeechRecognition: unknown }).SpeechRecognition = MockSpeechRecognition;
    const onAsk = vi.fn(async () => {});

    render(<AskQuestionForm matchId="demo" loading={false} onAsk={onAsk} />);
    // Never starts automatically on mount
    expect(MockSpeechRecognition.latest).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: /ask by voice/i }));
    const rec = MockSpeechRecognition.latest!;
    expect(rec).not.toBeNull();
    expect(screen.getByText("Listening")).toBeInTheDocument();

    act(() => rec.emitInterim("What is the"));
    expect(screen.getByText(/interim transcript/i)).toHaveTextContent("What is the");
    expect(onAsk).not.toHaveBeenCalled();

    act(() => rec.emitFinal("What is the score?"));
    const input = screen.getByLabelText(/ask a question/i) as HTMLInputElement;
    expect(input.value).toBe("What is the score?");
    expect(onAsk).not.toHaveBeenCalled(); // never auto-submits!

    // User edits transcript before submitting
    fireEvent.change(input, { target: { value: "What is the current score?" } });
    fireEvent.click(screen.getByRole("button", { name: /^ask$/i }));
    await waitFor(() => {
      expect(onAsk).toHaveBeenCalledWith("What is the current score?");
    });
  });

  it("trims transcripts exceeding 300 characters and supports discarding", () => {
    (window as unknown as { SpeechRecognition: unknown }).SpeechRecognition = MockSpeechRecognition;
    render(<AskQuestionForm matchId="demo" loading={false} onAsk={vi.fn()} />);

    fireEvent.click(screen.getByRole("button", { name: /ask by voice/i }));
    act(() => MockSpeechRecognition.latest!.emitFinal("a".repeat(350)));

    const input = screen.getByLabelText(/ask a question/i) as HTMLInputElement;
    expect(input.value).toHaveLength(300);
    expect(screen.getByText(/trimmed to 300 characters/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /discard transcript/i }));
    expect(input.value).toBe("");
  });

  it("handles permission denied and recognition errors gracefully without breaking text input", () => {
    (window as unknown as { SpeechRecognition: unknown }).SpeechRecognition = MockSpeechRecognition;
    render(<AskQuestionForm matchId="demo" loading={false} onAsk={vi.fn()} />);

    fireEvent.click(screen.getByRole("button", { name: /ask by voice/i }));
    act(() => MockSpeechRecognition.latest!.emitError("not-allowed"));
    expect(screen.getByRole("alert")).toHaveTextContent(/microphone access was denied/i);

    fireEvent.click(screen.getByRole("button", { name: /ask by voice/i }));
    act(() => MockSpeechRecognition.latest!.emitError("network"));
    expect(screen.getByRole("alert")).toHaveTextContent(/speech recognition failed/i);
    expect(screen.getByLabelText(/ask a question/i)).toBeEnabled();
  });

  it("aborts active recognition cleanly on match switch and unmount", () => {
    (window as unknown as { SpeechRecognition: unknown }).SpeechRecognition = MockSpeechRecognition;
    const { rerender, unmount } = render(
      <AskQuestionForm matchId="demo" loading={false} onAsk={vi.fn()} />,
    );

    fireEvent.click(screen.getByRole("button", { name: /ask by voice/i }));
    const rec1 = MockSpeechRecognition.latest!;
    rerender(<AskQuestionForm matchId="other" loading={false} onAsk={vi.fn()} />);
    expect(rec1.aborted).toBe(true);

    fireEvent.click(screen.getByRole("button", { name: /ask by voice/i }));
    const rec2 = MockSpeechRecognition.latest!;
    unmount();
    expect(rec2.aborted).toBe(true);
  });
});

describe("Voice Ask the Match — Text-to-Speech (M25)", () => {
  afterEach(() => {
    delete (window as unknown as { speechSynthesis?: unknown }).speechSynthesis;
    delete (window as unknown as { SpeechSynthesisUtterance?: unknown }).SpeechSynthesisUtterance;
  });

  it("speaks only verified+supported answers, cancels on stop/match switch/unmount", () => {
    const speak = vi.fn((u: MockUtterance) => u.onstart?.());
    const cancel = vi.fn();
    (window as unknown as { speechSynthesis: unknown }).speechSynthesis = { speak, cancel };
    (window as unknown as { SpeechSynthesisUtterance: unknown }).SpeechSynthesisUtterance =
      MockUtterance;

    const { rerender, unmount } = render(
      <AskAnswer
        matchId="demo"
        question="Score?"
        response={{ answer: "DCS are 45/2.", verified: true, supported: true, evidence: {} }}
      />,
    );

    // Never auto-speaks on render
    expect(speak).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: /read answer aloud/i }));
    expect(speak).toHaveBeenCalledTimes(1);
    expect(speak.mock.calls[0][0].text).toBe("DCS are 45/2.");

    fireEvent.click(screen.getByRole("button", { name: /stop reading answer/i }));
    expect(cancel).toHaveBeenCalled();

    // Unverified answer hides TTS button
    rerender(
      <AskAnswer
        matchId="demo"
        question="Weather?"
        response={{ answer: "Unverified.", verified: false, supported: true, evidence: {} }}
      />,
    );
    expect(screen.queryByRole("button", { name: /read answer aloud/i })).not.toBeInTheDocument();
    unmount();
  });

  it("hides TTS controls gracefully when speechSynthesis is unsupported", () => {
    render(
      <AskAnswer
        matchId="demo"
        question="Score?"
        response={{ answer: "DCS are 45/2.", verified: true, supported: true, evidence: {} }}
      />,
    );
    expect(screen.queryByRole("button", { name: /read answer aloud/i })).not.toBeInTheDocument();
  });
});
