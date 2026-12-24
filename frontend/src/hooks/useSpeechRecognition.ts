import { useCallback, useEffect, useRef, useState } from "react";

export type SpeechRecognitionState =
  | "idle"
  | "listening"
  | "transcript_ready"
  | "unsupported"
  | "permission_denied"
  | "error";

interface SpeechRecognitionAlternativeLike {
  readonly transcript: string;
}

interface SpeechRecognitionResultLike {
  readonly isFinal: boolean;
  readonly 0: SpeechRecognitionAlternativeLike;
}

interface SpeechRecognitionEventLike {
  readonly resultIndex: number;
  readonly results: ArrayLike<SpeechRecognitionResultLike>;
}

interface SpeechRecognitionErrorEventLike {
  readonly error: string;
}

interface SpeechRecognitionLike {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  maxAlternatives: number;
  onstart: (() => void) | null;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: ((event: SpeechRecognitionErrorEventLike) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
}

type SpeechRecognitionCtor = new () => SpeechRecognitionLike;

function getSpeechRecognitionCtor(): SpeechRecognitionCtor | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as {
    SpeechRecognition?: SpeechRecognitionCtor;
    webkitSpeechRecognition?: SpeechRecognitionCtor;
  };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

export interface UseSpeechRecognitionOptions {
  maxLength: number;
  onFinalTranscript: (transcript: string, wasTruncated: boolean) => void;
}

export function useSpeechRecognition({ maxLength, onFinalTranscript }: UseSpeechRecognitionOptions) {
  const [supported] = useState<boolean>(() => getSpeechRecognitionCtor() !== null);
  const [state, setState] = useState<SpeechRecognitionState>(() =>
    getSpeechRecognitionCtor() !== null ? "idle" : "unsupported",
  );
  const [interimTranscript, setInterimTranscript] = useState("");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const onFinalRef = useRef(onFinalTranscript);

  useEffect(() => {
    onFinalRef.current = onFinalTranscript;
  }, [onFinalTranscript]);

  const stop = useCallback(() => {
    const rec = recognitionRef.current;
    recognitionRef.current = null;
    if (rec) {
      rec.onstart = null;
      rec.onresult = null;
      rec.onerror = null;
      rec.onend = null;
      try {
        rec.abort();
      } catch {
        // Ignore browser abort race.
      }
    }
    setInterimTranscript("");
    setState((prev) => (prev === "listening" ? "idle" : prev));
  }, []);

  const reset = useCallback(() => {
    stop();
    setErrorMessage(null);
    if (supported) setState("idle");
  }, [stop, supported]);

  const start = useCallback(() => {
    const Ctor = getSpeechRecognitionCtor();
    if (!Ctor) {
      setState("unsupported");
      return;
    }

    stop();
    setErrorMessage(null);
    setInterimTranscript("");

    let rec: SpeechRecognitionLike;
    try {
      rec = new Ctor();
    } catch {
      setState("error");
      setErrorMessage("Unable to initialize browser speech recognition.");
      return;
    }

    rec.lang = "en-IN";
    rec.interimResults = true;
    rec.continuous = false;
    rec.maxAlternatives = 1;

    rec.onstart = () => {
      setState("listening");
    };

    rec.onresult = (event) => {
      let interim = "";
      let finalText = "";
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        const result = event.results[i];
        const piece = result[0]?.transcript ?? "";
        if (result.isFinal) {
          finalText += piece;
        } else {
          interim += piece;
        }
      }
      if (interim) {
        setInterimTranscript(interim.trim());
      }
      if (finalText.trim()) {
        const cleaned = finalText.trim();
        const truncated = cleaned.length > maxLength;
        const safeText = truncated ? cleaned.slice(0, maxLength) : cleaned;
        setInterimTranscript("");
        setState("transcript_ready");
        onFinalRef.current(safeText, truncated);
      }
    };

    rec.onerror = (event) => {
      if (event.error === "not-allowed" || event.error === "service-not-allowed") {
        setState("permission_denied");
        setErrorMessage(
          "Microphone access was denied. You can still type your question below.",
        );
      } else if (event.error === "aborted") {
        setState("idle");
      } else {
        setState("error");
        setErrorMessage("Speech recognition failed. Please try again or type your question.");
      }
      setInterimTranscript("");
      recognitionRef.current = null;
    };

    rec.onend = () => {
      recognitionRef.current = null;
      setInterimTranscript("");
      setState((prev) => (prev === "listening" ? "idle" : prev));
    };

    recognitionRef.current = rec;
    try {
      rec.start();
    } catch {
      recognitionRef.current = null;
      setState("error");
      setErrorMessage("Could not start microphone listening.");
    }
  }, [maxLength, stop]);

  useEffect(() => {
    return () => {
      stop();
    };
  }, [stop]);

  return {
    supported,
    state,
    interimTranscript,
    errorMessage,
    start,
    stop,
    reset,
  } as const;
}
