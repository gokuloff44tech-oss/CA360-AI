import { AnimatePresence, motion } from 'framer-motion';
import { X } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { MobileNav, MoreSheet, Sidebar } from '@/components/Sidebar';
import { Topbar } from '@/components/Topbar';
import { useStore } from '@/store/useStore';

export function AppLayout({ children }: { children: React.ReactNode }) {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [moreOpen, setMoreOpen] = useState(false);
  const navigate = useNavigate();
  const location = useLocation();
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
        <main className="flex-1 overflow-y-auto pb-20 lg:pb-4">
          <AnimatePresence mode="wait">
            <motion.div
              key="page"
              initial={{ opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.18 }}
              className="mx-auto max-w-[1400px] px-4 lg:px-6 py-5"
            >
              {children}
            </motion.div>
          </AnimatePresence>
        </main>
      </div>

      {location.pathname !== '/app/assistant' && (
        <button
          onClick={() => navigate('/app/assistant')}
          className="fixed bottom-20 lg:bottom-6 right-4 lg:right-6 z-40 no-print group flex flex-col items-center gap-1 text-white"
          aria-label="Ask CA360"
        >
          <div className="ca360-launcher">
            <div className="ca360-avatar ca360-avatar-large" style={{ width: 62, height: 62 }}>
              <div className="ca360-avatar-ring" />
              <div className="ca360-hair" />
              <div className="ca360-face">
                <span className="ca360-brow left" />
                <span className="ca360-brow right" />
                <span className="ca360-eye left" />
                <span className="ca360-eye right" />
                <span className="ca360-mouth" />
              </div>
              <div className="ca360-shoulders"><span>CA</span></div>
            </div>
          </div>
          <span className="px-3 py-1 rounded-full bg-slate-950/90 border border-cyan-300/25 text-[11.5px] font-bold shadow-lg">
            Ask CA360 AI
          </span>
        </button>
      )}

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
