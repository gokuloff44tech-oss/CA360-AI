import { useStore } from '@/store/useStore';
import { AppLayout } from '@/components/AppLayout';
import { Logo } from '@/components/Logo';
import { useNavigate } from 'react-router-dom';
import { motion } from 'framer-motion';
import { ShieldCheck, Sparkles, FileSearch, Scale, Play } from 'lucide-react';

export default function Welcome() {
  const boot = useStore(s => s.boot);
  const navigate = useNavigate();

  const launch = (demo?: 'gst' | null) => {
    boot(demo ?? null);
    navigate('/app');
  };

  return (
    <div className="min-h-screen bg-canvas dark:bg-navy-900 flex flex-col">
      <header className="flex items-center justify-between px-6 lg:px-10 h-16 border-b border-ink-200 dark:border-navy-700">
        <Logo size={28} />
        <span className="badge bg-amber-50 text-amber-700 border border-amber-200">Demo workspace • Synthetic data</span>
      </header>

      <main className="flex-1 flex items-center justify-center px-6 py-10">
        <div className="max-w-3xl w-full text-center">
          <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.4 }}>
            <h1 className="text-[34px] md:text-[44px] leading-[1.15] font-bold text-navy-900 dark:text-white tracking-tight">
              Your intelligent CA workspace.
            </h1>
            <p className="mt-4 text-[15px] md:text-[16px] text-ink-500 max-w-xl mx-auto leading-relaxed">
              Manage clients, verify records and review compliance workflows in one place.
            </p>
            <p className="mt-1.5 text-[13px] text-ink-400">One Workspace. Smarter CA Practice.</p>
          </motion.div>

          <motion.div
            initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.4, delay: 0.1 }}
            className="mt-8 flex flex-col sm:flex-row items-center justify-center gap-3"
          >
            <button onClick={() => launch(null)} className="btn-primary !h-11 !px-6 !text-[14px]">
              <Play size={17} /> Launch Interactive Demo
            </button>
            <button onClick={() => launch('gst')} className="btn-secondary !h-11 !px-6 !text-[14px]">
              <FileSearch size={17} /> Load GST Demo
            </button>
          </motion.div>

          <motion.div
            initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.5, delay: 0.25 }}
            className="mt-12 grid sm:grid-cols-3 gap-4 text-left"
          >
            {[
              { icon: <Scale size={18} />, title: 'GST reconciliation', body: 'Compare purchase records with GSTR-2B in integer paise and inspect every exception with supporting evidence.' },
              { icon: <ShieldCheck size={18} />, title: 'Human-in-the-loop review', body: 'AI-prepared findings stay drafts until a Chartered Accountant approves, rejects or returns them.' },
              { icon: <Sparkles size={18} />, title: 'Grounded assistant', body: 'CA360 answers only from your workspace data — never invents findings, citations or deadlines.' },
            ].map(f => (
              <div key={f.title} className="card p-5">
                <div className="h-9 w-9 rounded-lg bg-primary-50 text-primary-600 dark:bg-navy-700 flex items-center justify-center">{f.icon}</div>
                <h3 className="mt-3 text-[14px] font-semibold text-ink-900 dark:text-white">{f.title}</h3>
                <p className="mt-1 text-[12.5px] text-ink-500 leading-relaxed">{f.body}</p>
              </div>
            ))}
          </motion.div>

          <p className="mt-10 text-[12px] text-ink-400">
            No registration required. All data is synthetic and stored only in your browser.
          </p>
        </div>
      </main>
    </div>
  );
}
