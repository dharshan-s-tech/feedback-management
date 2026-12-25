import React, { useEffect, useRef, useState } from 'react';
import { AudioLines, Square } from 'lucide-react';

interface Recognition {
  lang: string;
  continuous: boolean;
  start: () => void;
  stop: () => void;
  abort: () => void;
  onresult: ((e: { resultIndex: number; results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
}
type Engine = new () => Recognition;

// Built into Chrome, Edge and Safari. Other browsers do not show the button.
const browser = window as unknown as { SpeechRecognition?: Engine; webkitSpeechRecognition?: Engine };
const SpeechEngine = browser.SpeechRecognition ?? browser.webkitSpeechRecognition;

const ERRORS: Record<string, string> = {
  'not-allowed': 'The microphone cannot be used. Allow it in your browser and try again.',
  'service-not-allowed': 'Your browser does not allow voice to text on this page.',
  'audio-capture': 'No microphone was found.',
  'no-speech': 'Nothing was heard. Please try again.',
  network: 'Voice to text needs an internet connection.',
  'language-not-supported': 'Your browser cannot turn this language into text.',
};

/** Adds what was said to the end of a text. */
export const addSpoken = (text: string, spoken: string) => (text.trim() ? `${text.trimEnd()} ${spoken}` : spoken);

/** Writes what people say, with the speech recognition of the browser in the language of the browser. */
export const SpeechButton: React.FC<{ onText: (spoken: string) => void; onError: (message: string) => void; disabled?: boolean; compact?: boolean }> = ({
  onText,
  onError,
  disabled,
  compact,
}) => {
  const [listening, setListening] = useState(false);
  const engine = useRef<Recognition | null>(null);
  const latest = useRef({ onText, onError });
  useEffect(() => {
    latest.current = { onText, onError };
  });

  // Never keeps listening after the form was sent or closed
  useEffect(() => () => engine.current?.abort(), []);
  useEffect(() => {
    if (disabled) engine.current?.abort();
  }, [disabled]);

  if (!SpeechEngine) return null;

  const toggle = () => {
    if (listening) return engine.current?.stop();
    const next = new SpeechEngine();
    next.lang = navigator.language;
    next.continuous = true;
    next.onresult = (e) => {
      for (let i = e.resultIndex; i < e.results.length; i += 1) {
        const spoken = e.results[i][0].transcript.trim();
        if (e.results[i].isFinal && spoken) latest.current.onText(spoken);
      }
    };
    next.onerror = (e) => {
      if (e.error !== 'aborted') latest.current.onError(ERRORS[e.error] ?? 'Voice to text does not work right now.');
    };
    next.onend = () => setListening(false);
    engine.current = next;
    next.start();
    setListening(true);
  };

  const label = listening ? 'Stop Listening' : 'Voice to Text';
  return (
    <button
      type="button"
      className="btn-secondary"
      disabled={disabled}
      aria-pressed={listening}
      aria-label={label}
      title={listening ? 'Listening. Speak now, and press again when you are done.' : 'Speak and your browser writes the text. Chrome sends the sound to Google for this.'}
      onClick={toggle}
    >
      {listening ? <Square size={14} color="var(--urgent-dot)" /> : <AudioLines size={14} />}
      {!compact && <span>{label}</span>}
    </button>
  );
};
