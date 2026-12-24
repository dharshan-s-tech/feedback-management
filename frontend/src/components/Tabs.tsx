import React from 'react';

export interface TabItem<K extends string> {
  key: K;
  label: string;
  icon?: React.ComponentType<{ size?: number }>;
}

/** Segmented buttons that switch between views or filters. */
export function Tabs<K extends string>({ items, value, onChange }: { items: ReadonlyArray<TabItem<K>>; value: K | undefined; onChange: (key: K) => void }) {
  return (
    <div className="ops-tabs">
      {items.map(({ key, label, icon: Icon }) => (
        <button key={key} type="button" aria-pressed={value === key} onClick={() => onChange(key)} className={`ops-tab${value === key ? ' active' : ''}`}>
          {Icon && <Icon size={14} />} {label}
        </button>
      ))}
    </div>
  );
}
