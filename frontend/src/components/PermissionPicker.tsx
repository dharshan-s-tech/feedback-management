import React from 'react';
import { CheckField } from './Modal';

export interface PermissionRow {
  key: string;
  category: string;
  description: string | null;
}

/** Checkboxes for permissions, grouped by area. */
export const PermissionPicker: React.FC<{ title: string; permissions: PermissionRow[]; value: string[]; onChange: (keys: string[]) => void }> = ({
  title,
  permissions,
  value,
  onChange,
}) => {
  const toggle = (key: string) => onChange(value.includes(key) ? value.filter((k) => k !== key) : [...value, key]);
  return (
    <div style={{ maxHeight: '280px', overflowY: 'auto', padding: '10px', borderRadius: '6px', backgroundColor: 'var(--bg-card-subtle)' }}>
      <div style={{ fontWeight: 600, marginBottom: '8px' }}>{title} ({value.length})</div>
      {[...new Set(permissions.map((p) => p.category))].map((group) => (
        <div key={group} style={{ marginBottom: '10px' }}>
          <div style={{ fontSize: '11px', fontWeight: 700, color: 'var(--text-subtle)', marginBottom: '4px' }}>{group}</div>
          <div className="ops-form-grid" style={{ gap: '6px' }}>
            {permissions.filter((p) => p.category === group).map((p) => (
              <CheckField key={p.key} title={`Technical ID: ${p.key}`} label={p.description || p.key} checked={value.includes(p.key)} onChange={() => toggle(p.key)} />
            ))}
          </div>
        </div>
      ))}
    </div>
  );
};
