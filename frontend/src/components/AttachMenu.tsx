import React, { useState } from 'react';
import { Link2, Paperclip, Upload } from 'lucide-react';
import { useOptions } from '../lib/options';

interface Props {
  label: string;
  disabled?: boolean;
  multiple?: boolean;
  onFiles: (files: File[]) => void;
  /** Gets a complete address. A rejected promise keeps the text, so that it can be corrected. */
  onLink: (url: string) => void | Promise<void>;
}

/** Same rule as the server: a complete web address, with "https://" added when it is missing. */
const toWebAddress = (text: string) => {
  try {
    const url = new URL(text.includes('://') ? text : `https://${text}`);
    return /^https?:$/.test(url.protocol) && url.hostname.includes('.') ? url.href : null;
  } catch {
    return null;
  }
};

/** Paperclip button: files from this device, or a link to a file that is stored elsewhere. */
export const AttachMenu: React.FC<Props> = ({ label, disabled, multiple, onFiles, onLink }) => {
  const { choices } = useOptions();
  const [open, setOpen] = useState(false);
  const [link, setLink] = useState('');
  const [error, setError] = useState('');
  const [adding, setAdding] = useState(false);

  const addLink = async () => {
    const url = toWebAddress(link.trim());
    if (!url) return setError('Please enter a full web address that starts with https://');
    setError('');
    setAdding(true);
    try {
      await onLink(url);
      setLink('');
      setOpen(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'The link could not be added');
    } finally {
      setAdding(false);
    }
  };

  return (
    <>
      <button type="button" className="btn-secondary" disabled={disabled} aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        <Paperclip size={14} /> {label}
      </button>
      {open && (
        <div role="group" aria-label={label} style={{ order: 1, flexBasis: '100%', display: 'flex', flexDirection: 'column', gap: '8px', padding: '10px', borderRadius: '8px', backgroundColor: 'var(--bg-card-subtle)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
            <label className="btn-secondary" style={{ cursor: 'pointer' }}>
              <Upload size={14} /> <span>Choose from this device</span>
              <input
                type="file"
                multiple={multiple}
                disabled={disabled}
                className="visually-hidden"
                onChange={(e) => {
                  const picked = Array.from(e.target.files || []);
                  e.target.value = ''; // so the same file can be picked again
                  if (picked.length === 0) return;
                  setOpen(false);
                  onFiles(picked);
                }}
              />
            </label>
            <small style={{ color: 'var(--text-subtle)' }}>{choices('upload_types').map((t) => t.label).join(', ')}</small>
          </div>
          <div style={{ display: 'flex', gap: '8px' }}>
            <input
              type="text"
              inputMode="url"
              aria-label="Link"
              placeholder="Or paste a link, for example from OneDrive"
              value={link}
              // Otherwise the form around it could be sent without the link
              ref={(input) => input?.setCustomValidity(link.trim() ? 'Press "Add Link" first, or clear this field' : '')}
              onChange={(e) => { setLink(e.target.value); setError(''); }}
              onKeyDown={(e) => {
                if (e.key !== 'Enter') return;
                e.preventDefault();
                if (link.trim() && !adding) void addLink();
              }}
              style={{ flex: 1, minWidth: 0, height: '34px', padding: '0 10px', fontSize: '13px' }}
            />
            <button type="button" className="btn-secondary" disabled={adding || !link.trim()} onClick={addLink}>
              <Link2 size={14} /> {adding ? 'Adding...' : 'Add Link'}
            </button>
          </div>
          {error && <span role="alert" style={{ fontSize: '12px', color: 'var(--urgent-text)' }}>{error}</span>}
        </div>
      )}
    </>
  );
};
