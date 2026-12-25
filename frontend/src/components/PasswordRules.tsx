import React from 'react';
import { Check, Circle } from 'lucide-react';
import { usePasswordRule } from '../lib/authConfig';

/** The password rules of the server, ticked off while typing. */
export const PasswordRules: React.FC<{ value: string }> = ({ value }) => {
  const { minLength, minDistinct } = usePasswordRule();
  if (!minLength || !minDistinct) return null;
  const rules = [
    { text: `At least ${minLength} characters`, met: value.length >= minLength },
    { text: `At least ${minDistinct} different characters`, met: new Set(value).size >= minDistinct },
  ];
  return (
    <ul aria-label="Password rules" style={{ listStyle: 'none', padding: 0, margin: '6px 0 0', fontSize: '11.5px', display: 'flex', flexDirection: 'column', gap: '3px' }}>
      {rules.map((r) => (
        <li key={r.text} style={{ display: 'flex', alignItems: 'center', gap: '6px', color: r.met ? 'var(--resolved-text)' : 'var(--text-subtle)' }}>
          {r.met ? <Check size={12} aria-label="Done:" /> : <Circle size={12} aria-label="Missing:" />} {r.text}
        </li>
      ))}
    </ul>
  );
};
