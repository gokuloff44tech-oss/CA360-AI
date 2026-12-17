import { AnimatePresence, motion } from 'framer-motion';
import { ArrowLeft, Bot, X } from 'lucide-react';
import { useEffect, useState, useLayoutEffect, useRef } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { MobileNav, MoreSheet, Sidebar } from '@/components/Sidebar';
import { Topbar } from '@/components/Topbar';
import { isDemoMode } from '@/lib/service';
import { useStore } from '@/store/useStore';

export function AppLayout({ children }: { children: React.ReactNode }) {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [moreOpen, setMoreOpen] = useState(false);
  const navigate = useNavigate();
  const online = useStore(s => s.backendOnline);
  const location = useLocation();
  const main = useRef<HTMLElement>(null);
  const visits = useRef(new Map<number, { key: string, scroll: number }>());
  const index = Number(window.history.state?.idx ?? 0);
  useLayoutEffect(() => {
    const view = main.current;
    if (!view) return;
    const previous = visits.current.get(index);
    view.scrollTop = previous?.key === location.key ? previous.scroll : 0;
    visits.current.set(index, { key: location.key, scroll: view.scrollTop });
    return () => {
      visits.current.set(index, { key: location.key, scroll: view.scrollTop });
    };
  }, [location.key, index, online]);
  const checked = useStore(s => s.backendChecked);
  const theme = useStore(s => s.theme);
  const syncWorkspace = useStore(s => s.syncWorkspace);

  useEffect(() => {
    void syncWorkspace();
  }, [syncWorkspace]);

  useEffect(() => {
    document.documentElement.classList.toggle('dark', theme === 'dark');
  }, [theme]);

  useEffect(() => {
    const h = () => setMoreOpen(true);
    window.addEventListener('ca360:more', h);
    return () => window.removeEventListener('ca360:more', h);
  }, []);

  if (!isDemoMode() && !online) {
    return <main className="min-h-screen grid place-items-center bg-canvas px-6">
      <section role="alert" className="card max-w-md p-6 space-y-4">
        <h1 className="text-xl font-semibold">{checked ? 'Backend connection or save failed' : 'Connecting to CA360…'}</h1>
        {checked && <>
          <p>Check the API on port 8000. Recent changes may be unsaved. No local demo has been substituted.</p>
          <button className="btn-primary" onClick={() => void syncWorkspace()}>Retry connection</button>
        </>}
      </section>
    </main>;
  }
  return (
    <div className="h-screen flex overflow-hidden bg-canvas dark:bg-navy-900">
      <div className="hidden lg:block h-full shrink-0 no-print">
        <Sidebar />
      </div>

      {sidebarOpen && (
        <div className="fixed inset-0 z-50 lg:hidden no-print">
          <div className="absolute inset-0 bg-navy-900/40" onClick={() => setSidebarOpen(false)} />
          <div className="absolute left-0 top-0 h-full animate-fade-in">
            <Sidebar onNavigate={() => setSidebarOpen(false)} />
          </div>
        </div>
      )}

      <div className="flex-1 flex flex-col min-w-0">
        <Topbar onOpenSidebar={() => setSidebarOpen(true)} />
        <main ref={main} className="flex-1 overflow-y-auto pb-20 lg:pb-4">
          <AnimatePresence mode="wait">
            <motion.div
              key="page"
              initial={{ opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.18 }}
              className="mx-auto max-w-[1400px] px-4 lg:px-6 py-5"
            >
              {location.pathname !== '/app' && (
                <button type="button" className="btn-secondary mb-3 no-print"
                  onClick={() => visits.current.has(index - 1) ? navigate(-1) : navigate('/app', { replace: true })}>
                  <ArrowLeft size={16} /> {visits.current.has(index - 1) ? 'Back' : 'Practice Overview'}
                </button>
              )}
              {children}
            </motion.div>
          </AnimatePresence>
        </main>
      </div>

      <button
        onClick={() => navigate('/app/assistant')}
        className="fixed bottom-20 lg:bottom-6 right-4 lg:right-6 z-40 no-print flex items-center gap-2 rounded-full bg-navy-900 text-white pl-4 pr-5 h-12 shadow-lift hover:bg-navy-800 transition-colors"
        aria-label="Ask CA360"
      >
        <Bot size={19} className="text-primary-300" />
        <span className="text-[13px] font-semibold">Ask CA360</span>
      </button>

      <MobileNav />
      <MoreSheet open={moreOpen} onClose={() => setMoreOpen(false)} />
    </div>
  );
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-3 mb-5">
      <div>
        <h1 className="text-[22px] font-bold text-ink-900 dark:text-white">{title}</h1>
        {subtitle && <p className="text-[13px] text-ink-500 mt-1 max-w-2xl">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export { X };
