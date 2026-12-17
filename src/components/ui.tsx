import { X } from 'lucide-react';
import { useEffect, type ReactNode } from 'react';

export function Drawer({ open, onClose, title, subtitle, children, footer }: {
  open: boolean; onClose: () => void; title: string; subtitle?: string;
  children: ReactNode; footer?: ReactNode;
}) {
  useEffect(() => {
    const h = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    if (open) window.addEventListener('keydown', h);
    return () => window.removeEventListener('keydown', h);
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex justify-end no-print" role="dialog" aria-modal>
      <div className="absolute inset-0 bg-navy-900/40 backdrop-blur-[2px]" onClick={onClose} />
      <aside className="relative w-full max-w-xl bg-white dark:bg-navy-800 shadow-drawer h-full flex flex-col animate-fade-in">
        <header className="flex items-start justify-between gap-4 border-b border-ink-200 dark:border-navy-700 px-5 py-4">
          <div>
            <h3 className="text-[15px] font-semibold text-ink-900 dark:text-white">{title}</h3>
            {subtitle && <p className="text-[12px] text-ink-500 mt-0.5">{subtitle}</p>}
          </div>
          <button onClick={onClose} className="btn-ghost !px-2" aria-label="Close">
            <X size={17} />
          </button>
        </header>
        <div className="flex-1 overflow-y-auto px-5 py-4">{children}</div>
        {footer && <footer className="border-t border-ink-200 dark:border-navy-700 px-5 py-3 flex flex-wrap gap-2">{footer}</footer>}
      </aside>
    </div>
  );
}

export function Modal({ open, onClose, title, children, footer, width = 'max-w-lg' }: {
  open: boolean; onClose: () => void; title: string; children: ReactNode;
  footer?: ReactNode; width?: string;
}) {
  useEffect(() => {
    const h = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    if (open) window.addEventListener('keydown', h);
    return () => window.removeEventListener('keydown', h);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 no-print" role="dialog" aria-modal>
      <div className="absolute inset-0 bg-navy-900/40 backdrop-blur-[2px]" onClick={onClose} />
      <div className={`relative w-full ${width} bg-white dark:bg-navy-800 rounded-xl shadow-lift animate-fade-in`}>
        <header className="flex items-center justify-between border-b border-ink-200 dark:border-navy-700 px-5 py-3.5">
          <h3 className="text-[15px] font-semibold text-ink-900 dark:text-white">{title}</h3>
          <button onClick={onClose} className="btn-ghost !px-2" aria-label="Close"><X size={17} /></button>
        </header>
        <div className="px-5 py-4 max-h-[70vh] overflow-y-auto">{children}</div>
        {footer && <footer className="border-t border-ink-200 dark:border-navy-700 px-5 py-3 flex justify-end gap-2">{footer}</footer>}
      </div>
    </div>
  );
}

export function Badge({ tone, children, className = '' }: { tone: 'green' | 'amber' | 'red' | 'blue' | 'gray' | 'teal'; children: ReactNode; className?: string }) {
  const tones: Record<string, string> = {
    green: 'bg-emerald-50 text-emerald-700 border border-emerald-200',
    amber: 'bg-amber-50 text-amber-700 border border-amber-200',
    red: 'bg-red-50 text-red-700 border border-red-200',
    blue: 'bg-blue-50 text-blue-700 border border-blue-200',
    gray: 'bg-ink-100 text-ink-600 border border-ink-200',
    teal: 'bg-teal2-50 text-teal2-700 border border-teal2-200',
  };
  return <span className={`badge ${tones[tone]} ${className}`}>{children}</span>;
}

export function EmptyState({ icon, title, body, action }: {
  icon: ReactNode; title: string; body: string; action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center text-center py-14 px-6">
      <div className="h-12 w-12 rounded-full bg-ink-100 dark:bg-navy-700 flex items-center justify-center text-ink-500 mb-3">
        {icon}
      </div>
      <h4 className="text-[15px] font-semibold text-ink-900 dark:text-white">{title}</h4>
      <p className="text-[13px] text-ink-500 mt-1 max-w-sm">{body}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function Progress({ value }: { value: number }) {
  return (
    <div className="h-2 w-full rounded-full bg-ink-100 dark:bg-navy-700 overflow-hidden">
      <div
        className="h-full rounded-full bg-primary-500 transition-all duration-500"
        style={{ width: `${Math.min(100, Math.max(0, value))}%` }}
      />
    </div>
  );
}
