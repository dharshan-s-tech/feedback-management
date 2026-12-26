import React from 'react';
import { TicketRow } from '../lib/api';
import { HoverCard } from './HoverCard';

/** Around the summary of a ticket: resting the mouse on it shows the description and the latest update. */
export const TicketPreview: React.FC<{ ticket: TicketRow; children: React.ReactNode }> = ({ ticket, children }) => (
  <HoverCard
    title={ticket.subject}
    text={ticket.original_description}
    // The server leaves the internal remarks out for clients
    notes={[{ label: 'Latest update', text: ticket.client_status_note }, { label: 'Internal remarks', text: ticket.remarks }]}
  >
    {children}
  </HoverCard>
);
