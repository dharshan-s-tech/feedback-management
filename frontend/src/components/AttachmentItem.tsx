import React, { useState } from 'react';
import { Download, File, FileAudio, FileImage, FileSpreadsheet, FileText, ExternalLink, Play } from 'lucide-react';
import { apiFetch, TicketRow } from '../lib/api';
import { useOptions } from '../lib/options';

type Attachment = TicketRow['attachments'][number];

const FileIcon: React.FC<{ mime: string }> = ({ mime }) => {
  if (/^image\//.test(mime)) return <FileImage size={13} />;
  if (/^audio\//.test(mime)) return <FileAudio size={13} />;
  if (/sheet|excel|csv/.test(mime)) return <FileSpreadsheet size={13} />;
  return /pdf|text|word|document/.test(mime) ? <FileText size={13} /> : <File size={13} />;
};

const formatSize = (bytes: number) =>
  bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;

/** A file of a ticket: kind, size and download, and a player for voice notes. */
export const AttachmentItem: React.FC<{ attachment: Attachment; showVerdict: boolean; onError: (message: string) => void }> = ({
  attachment,
  showVerdict,
  onError,
}) => {
  const { labelOf } = useOptions();
  const [audioUrl, setAudioUrl] = useState('');
  // Browsers record sound into WebM files, which the server recognises as video
  const isAudio = /^audio\//.test(attachment.mime_type) || attachment.file_name.endsWith('.webm');

  const withUrl = async (open: (url: string) => void) => {
    try {
      open((await apiFetch<{ download_url: string }>(`/evidence/${attachment.id}/download-url`)).download_url);
    } catch (err) {
      onError(err instanceof Error ? err.message : 'The file could not be opened');
    }
  };

  if (attachment.link_url) {
    return (
      <a href={attachment.link_url} target="_blank" rel="noopener noreferrer" className="btn-secondary" title={`Opens ${attachment.link_url}`} style={{ padding: '6px 10px', fontSize: '12px', textDecoration: 'none', maxWidth: '100%', overflowWrap: 'anywhere' }}>
        <ExternalLink size={13} style={{ flexShrink: 0 }} /> <span>{attachment.file_name}</span>
      </a>
    );
  }

  return (
    <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '6px' }}>
      <button
        type="button"
        onClick={() => withUrl((url) => window.open(url, '_blank', 'noopener,noreferrer'))}
        className="btn-secondary"
        title="Download"
        style={{ padding: '6px 10px', fontSize: '12px' }}
      >
        <FileIcon mime={attachment.mime_type} />
        <span>{attachment.file_name}</span>
        <span style={{ color: 'var(--text-subtle)' }}>{formatSize(attachment.size_bytes)}</span>
        {showVerdict && (
          <span className={`badge ${attachment.scan_verdict === 'clean' ? 'badge-resolved' : 'badge-high'}`} style={{ fontSize: '10px' }}>
            {labelOf('scan_verdicts', attachment.scan_verdict)}
          </span>
        )}
        <Download size={12} />
      </button>
      {isAudio && !audioUrl && (
        <button type="button" onClick={() => withUrl(setAudioUrl)} className="btn-secondary" style={{ padding: '6px 10px', fontSize: '12px' }}>
          <Play size={12} /> Play
        </button>
      )}
      {audioUrl && <audio controls autoPlay src={audioUrl} aria-label={attachment.file_name} onError={() => onError('This recording cannot be played here. Download it instead.')} />}
    </div>
  );
};
