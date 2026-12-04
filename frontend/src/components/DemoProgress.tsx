import { CheckCircle2, Circle, PlayCircle } from 'lucide-react';
import { useStore } from '../hooks/useStore';
import { useT } from '../i18n';
import { fmtTime } from '../utils/format';

export default function DemoProgress({ always = false }: { always?: boolean }) {
  const t = useT();
  const sim = useStore((s) => s.simulation);
  const rooms = useStore((s) => s.rooms);
  const demo = sim?.demo;
  if (!demo || (!demo.active && !always)) return null;
  const room = rooms.find((r) => r.id === demo.room_id);
  const done = demo.steps.filter((s) => s.done_at).length;
  return (
    <div className="card overflow-hidden" data-testid="demo-progress">
      <div className="flex items-center justify-between border-b border-line/60 bg-gradient-to-r from-[#FF6B3D]/15 to-transparent px-5 py-3">
        <div className="flex items-center gap-2 text-sm font-semibold">
          <PlayCircle size={16} className="text-[#FF8A3D]" /> {t('demo.progress')}
          {room && <span className="font-normal text-muted">· {room.name}, {t('common.floor')} {room.floor_number}</span>}
        </div>
        <span className="text-xs text-muted">
          {done}/{demo.steps.length} · {demo.active ? `${demo.elapsed_seconds.toFixed(0)} s` : '—'}
        </span>
      </div>
      <ol className="grid gap-x-4 gap-y-1.5 p-4 sm:grid-cols-2">
        {demo.steps.map((s, i) => (
          <li key={s.key} className={`flex items-start gap-2 text-[13px] ${s.done_at ? 'text-ink' : 'text-muted/70'}`}>
            {s.done_at ? <CheckCircle2 size={15} className="mt-0.5 shrink-0 text-ok" /> : <Circle size={15} className="mt-0.5 shrink-0" />}
            <span className="flex-1">
              {i + 1}. {s.label}
            </span>
            {s.done_at && <span className="text-[11px] text-muted">{fmtTime(s.done_at)}</span>}
          </li>
        ))}
      </ol>
    </div>
  );
}
