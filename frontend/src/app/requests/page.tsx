'use client';
import { useRouter } from 'next/navigation';
import { useState } from 'react';
import { Panel } from '../ops';
import { History, Flow } from '../graph/History';
import s from '../graph/graph.module.css';

export default function Requests() {
  const router = useRouter();
  const [id, set] = useState('');
  return (
    <Panel title="Requests" info="Search original requests and inspect each correction.">
      <div className={s.explorer}>
        <History failure="" open={set} focus={(node) => router.push('/graph?node=' + node)} />
        {id && <Flow id={id} close={() => set('')} />}
      </div>
    </Panel>
  );
}
