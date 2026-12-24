import { useCallback, useEffect, useState } from "react";

function hasSpeechSynthesis(): boolean {
  return (
    typeof window !== "undefined" &&
    "speechSynthesis" in window &&
    typeof window.SpeechSynthesisUtterance !== "undefined"
  );
}

export function useSpeechSynthesis() {
  const [supported] = useState<boolean>(() => hasSpeechSynthesis());
  const [speaking, setSpeaking] = useState(false);

  const stop = useCallback(() => {
    if (!hasSpeechSynthesis()) return;
    try {
      window.speechSynthesis.cancel();
    } catch {
      // Ignore browser cancel errors.
    }
    setSpeaking(false);
  }, []);

  const speak = useCallback(
    (text: string) => {
      const cleaned = text.trim();
      if (!cleaned || !hasSpeechSynthesis()) return;
      stop();

      const utterance = new window.SpeechSynthesisUtterance(cleaned);
      utterance.lang = "en-IN";
      utterance.onstart = () => setSpeaking(true);
      utterance.onend = () => setSpeaking(false);
      utterance.onerror = () => setSpeaking(false);

      try {
        setSpeaking(true);
        window.speechSynthesis.speak(utterance);
      } catch {
        setSpeaking(false);
      }
    },
    [stop],
  );

  useEffect(() => {
    return () => {
      stop();
    };
  }, [stop]);

  return { supported, speaking, speak, stop } as const;
}
