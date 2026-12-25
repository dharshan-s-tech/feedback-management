import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Plus } from 'lucide-react';
import { apiFetch, QuickReply } from '../lib/api';
import { useConfirm } from '../lib/confirm';
import { usePagedList } from '../lib/usePagedList';
import { useSubmit } from '../lib/useSubmit';
import { FormError, TableNote } from './Feedback';
import { ListControls } from './ListControls';
import { Field, FormModal } from './Modal';

const smallButton = { padding: '3px 9px', fontSize: '11.5px' };

/** Reusable texts for status updates to clients. */
export const QuickRepliesPanel: React.FC = () => {
  const confirm = useConfirm();
  const { submit, submitting, error } = useSubmit();
  const [editing, setEditing] = useState<QuickReply | 'new' | null>(null);
  const query = useQuery({ queryKey: ['quick-replies'], queryFn: () => apiFetch<{ data: QuickReply[] }>('/quick-replies') });
  const list = usePagedList(query.data?.data || [], (r) => `${r.title} ${r.content}`);

  const remove = async (r: QuickReply) => {
    if (!(await confirm({ title: 'Delete quick reply', text: `${r.title} is deleted for everyone. Updates already sent stay.`, confirmLabel: 'Delete' }))) return;
    return submit(async () => {
      await apiFetch(`/quick-replies/${r.id}`, { method: 'DELETE' });
      await query.refetch();
    });
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
      <FormError message={error} />
      <ListControls list={list} placeholder="Search quick replies">
        <button type="button" className="btn-primary" onClick={() => setEditing('new')}><Plus size={14} /> Add Quick Reply</button>
      </ListControls>
      <div className="ops-card" style={{ padding: 0 }}>
        <table className="ops-table">
          <thead><tr><th>Name</th><th>Text the client sees</th><th></th></tr></thead>
          <tbody>
            <TableNote colSpan={3} query={query} isEmpty={list.visible.length === 0} empty="No quick replies. Add texts you send to clients often." />
            {list.visible.map((r) => (
              <tr key={r.id}>
                <td style={{ fontWeight: 600 }}>{r.title}</td>
                <td>{r.content}</td>
                <td>
                  <div style={{ display: 'flex', gap: '6px' }}>
                    <button type="button" className="btn-secondary" style={smallButton} onClick={() => setEditing(r)}>Edit</button>
                    <button type="button" disabled={submitting} className="btn-secondary" style={smallButton} onClick={() => remove(r)}>Delete</button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {editing && (
        <QuickReplyModal
          reply={editing === 'new' ? undefined : editing}
          onClose={() => setEditing(null)}
          onSaved={async () => {
            await query.refetch();
            setEditing(null);
          }}
        />
      )}
    </div>
  );
};

const QuickReplyModal: React.FC<{ reply?: QuickReply; onClose: () => void; onSaved: () => Promise<void> }> = ({ reply, onClose, onSaved }) => {
  const { submit, submitting, error } = useSubmit();
  const [title, setTitle] = useState(reply?.title ?? '');
  const [content, setContent] = useState(reply?.content ?? '');

  const save = () =>
    submit(async () => {
      await apiFetch(reply ? `/quick-replies/${reply.id}` : '/quick-replies', { method: reply ? 'PUT' : 'POST', body: JSON.stringify({ title, content }) });
      await onSaved();
    });

  return (
    <FormModal title={reply ? `Edit ${reply.title}` : 'Add Quick Reply'} submitLabel={reply ? 'Save Changes' : 'Add Quick Reply'} onClose={onClose} onSubmit={save} submitting={submitting} error={error}>
      <Field label="Name *"><input required minLength={2} maxLength={80} value={title} onChange={(e) => setTitle(e.target.value)} /></Field>
      <Field label="Text the client sees *"><textarea required minLength={3} rows={3} value={content} onChange={(e) => setContent(e.target.value)} /></Field>
    </FormModal>
  );
};
