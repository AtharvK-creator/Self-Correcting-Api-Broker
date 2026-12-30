'use client';
import Reviews from '../broker/Reviews';
import { Panel, useAccess } from '../ops';

export default function Approvals() {
  const { write, review } = useAccess();
  return (
    <Panel title="Approval queue">
      {write || review ? <Reviews standalone /> : 'Reviewer or developer access required.'}
    </Panel>
  );
}
