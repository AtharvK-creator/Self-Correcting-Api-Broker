import Link from 'next/link';
import Explorer from './Explorer';
import s from './graph.module.css';

export default function GraphExplorerPage() {
  return <main className={s.page}>
    <Link href="/dashboard">← Dashboard</Link>
    <h1>Graph explorer</h1>
    <Explorer />
  </main>;
}
