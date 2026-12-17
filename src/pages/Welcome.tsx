import { useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { motion } from 'framer-motion';
import {
  ArrowRight, CheckCircle2, FileCheck2, Fingerprint, LockKeyhole,
  Mail, Scale, ShieldCheck, Sparkles, Workflow,
} from 'lucide-react';
import { Logo } from '@/components/Logo';
import { useStore } from '@/store/useStore';

const highlights = [
  { icon: Scale, title: 'GST reconciliation', detail: 'Trace every mismatch with clear supporting evidence.' },
  { icon: FileCheck2, title: 'Document intelligence', detail: 'Organise records and spot missing information faster.' },
  { icon: ShieldCheck, title: 'CA-led approvals', detail: 'Keep professional review and sign-off in human hands.' },
];

export default function Welcome() {
  const boot = useStore(s => s.boot);
  const navigate = useNavigate();
  const [email, setEmail] = useState('');
  const [error, setError] = useState('');

  const enterWorkspace = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const normalizedEmail = email.trim();
    if (!normalizedEmail) {
      setError('Enter your work email to continue.');
      return;
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(normalizedEmail)) {
      setError('Enter a valid email address.');
      return;
    }
    setError('');
    boot(null);
    navigate('/app');
  };

  const launchGstDemo = () => {
    boot('gst');
    navigate('/app/gst');
  };

  return (
    <main className="min-h-screen bg-[#f6f8fc] text-[#15213b]">
      <div className="pointer-events-none fixed inset-0 overflow-hidden" aria-hidden="true">
        <div className="absolute -left-40 -top-40 h-[30rem] w-[30rem] rounded-full bg-blue-200/30 blur-3xl" />
        <div className="absolute -bottom-48 right-0 h-[34rem] w-[34rem] rounded-full bg-indigo-200/30 blur-3xl" />
        <div className="absolute inset-0 opacity-[0.22]" style={{ backgroundImage: 'radial-gradient(#8ca2c6 0.7px, transparent 0.7px)', backgroundSize: '22px 22px' }} />
      </div>

      <header className="relative z-10 mx-auto flex h-[76px] max-w-[1440px] items-center justify-between px-5 sm:px-8 lg:px-12">
        <Logo size={34} />
        <div className="hidden items-center gap-2 rounded-full border border-emerald-200 bg-white/80 px-3.5 py-2 text-[11px] font-semibold text-emerald-700 shadow-sm sm:flex">
          <span className="h-2 w-2 rounded-full bg-emerald-500" />
          DEMO ENVIRONMENT · SYNTHETIC DATA
        </div>
        <a href="https://github.com/gokuloff44tech-oss/CA360-AI" target="_blank" rel="noreferrer" className="text-xs font-semibold text-slate-500 transition hover:text-blue-700">
          Project repository ↗
        </a>
      </header>

      <section className="relative z-10 mx-auto grid min-h-[calc(100vh-76px)] max-w-[1440px] items-center gap-12 px-5 pb-12 pt-5 sm:px-8 lg:grid-cols-[1.08fr_0.92fr] lg:gap-16 lg:px-12 lg:pb-16">
        <motion.div
          initial={{ opacity: 0, y: 18 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.55 }}
          className="mx-auto w-full max-w-[650px] lg:mx-0"
        >
          <div className="mb-7 inline-flex items-center gap-2 rounded-full border border-blue-100 bg-white/80 px-3.5 py-2 text-[11px] font-bold tracking-[0.13em] text-blue-700 shadow-sm">
            <Sparkles size={14} /> THE MODERN CA PRACTICE WORKSPACE
          </div>
          <h1 className="max-w-[620px] text-[42px] font-bold leading-[1.08] tracking-[-0.045em] text-[#14213d] sm:text-[54px] lg:text-[62px]">
            Clarity for every
            <span className="block bg-gradient-to-r from-blue-700 via-indigo-600 to-violet-600 bg-clip-text text-transparent">compliance decision.</span>
          </h1>
          <p className="mt-6 max-w-[550px] text-[15px] leading-7 text-slate-600 sm:text-[16px]">
            One intelligent workspace to manage clients, validate documents and move from reconciliation to review with confidence.
          </p>

          <div className="mt-10 grid gap-5 sm:grid-cols-3">
            {highlights.map(({ icon: Icon, title, detail }, index) => (
              <motion.div
                key={title}
                initial={{ opacity: 0, y: 12 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ delay: 0.12 + index * 0.1, duration: 0.4 }}
                className="rounded-2xl border border-white bg-white/75 p-4 shadow-[0_8px_30px_rgba(31,55,99,0.05)] backdrop-blur"
              >
                <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-xl bg-blue-50 text-blue-700">
                  <Icon size={19} strokeWidth={1.9} />
                </div>
                <h2 className="text-[12px] font-bold text-slate-800">{title}</h2>
                <p className="mt-1.5 text-[11px] leading-[1.65] text-slate-500">{detail}</p>
              </motion.div>
            ))}
          </div>

          <div className="mt-9 flex flex-wrap items-center gap-x-6 gap-y-3 text-[11px] font-medium text-slate-500">
            <span className="inline-flex items-center gap-2"><CheckCircle2 size={14} className="text-emerald-600" /> Evidence-first workflows</span>
            <span className="inline-flex items-center gap-2"><CheckCircle2 size={14} className="text-emerald-600" /> Human-in-the-loop review</span>
          </div>
        </motion.div>

        <motion.div
          initial={{ opacity: 0, y: 18 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.55, delay: 0.12 }}
          className="mx-auto w-full max-w-[470px]"
        >
          <div className="overflow-hidden rounded-[28px] border border-white bg-white shadow-[0_28px_90px_rgba(28,48,88,0.13)]">
            <div className="h-1.5 bg-gradient-to-r from-blue-700 via-indigo-500 to-violet-500" />
            <div className="px-7 pb-8 pt-8 sm:px-9 sm:pt-10">
              <div className="mb-7 flex h-12 w-12 items-center justify-center rounded-2xl bg-blue-50 text-blue-700">
                <Fingerprint size={25} strokeWidth={1.8} />
              </div>
              <p className="text-[11px] font-bold uppercase tracking-[0.16em] text-blue-700">Welcome to CA360 AI</p>
              <h2 className="mt-2 text-[29px] font-bold tracking-[-0.035em] text-slate-900">Enter your workspace</h2>
              <p className="mt-2 text-[13px] leading-6 text-slate-500">
                Use your work email to open the interactive demonstration.
              </p>

              <form onSubmit={enterWorkspace} noValidate className="mt-8">
                <label htmlFor="work-email" className="mb-2 block text-[12px] font-semibold text-slate-700">Work email</label>
                <div className={`flex h-[52px] items-center gap-3 rounded-xl border bg-slate-50/70 px-4 transition focus-within:border-blue-500 focus-within:bg-white focus-within:ring-4 focus-within:ring-blue-500/10 ${error ? 'border-rose-400' : 'border-slate-200'}`}>
                  <Mail size={17} className="shrink-0 text-slate-400" />
                  <input
                    id="work-email"
                    name="email"
                    type="email"
                    autoComplete="email"
                    inputMode="email"
                    value={email}
                    onChange={event => { setEmail(event.target.value); if (error) setError(''); }}
                    placeholder="you@yourfirm.com"
                    aria-invalid={Boolean(error)}
                    aria-describedby={error ? 'email-error' : 'email-hint'}
                    className="h-full min-w-0 flex-1 bg-transparent text-[13px] text-slate-800 outline-none placeholder:text-slate-400"
                  />
                </div>
                {error ? (
                  <p id="email-error" role="alert" className="mt-2 text-[11px] font-medium text-rose-600">{error}</p>
                ) : (
                  <p id="email-hint" className="mt-2 text-[11px] text-slate-400">Demo access only. No account or password is required.</p>
                )}

                <button type="submit" className="mt-6 flex h-[52px] w-full items-center justify-center gap-2 rounded-xl bg-[#1e4fd6] px-5 text-[13px] font-bold text-white shadow-[0_8px_18px_rgba(30,79,214,0.22)] transition hover:-translate-y-0.5 hover:bg-[#1945c1] hover:shadow-[0_12px_24px_rgba(30,79,214,0.28)] focus:outline-none focus:ring-4 focus:ring-blue-500/25">
                  Continue to workspace <ArrowRight size={17} />
                </button>
              </form>

              <div className="my-6 flex items-center gap-3">
                <div className="h-px flex-1 bg-slate-100" />
                <span className="text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-400">or explore directly</span>
                <div className="h-px flex-1 bg-slate-100" />
              </div>

              <button type="button" onClick={launchGstDemo} className="flex h-[50px] w-full items-center justify-center gap-2 rounded-xl border border-slate-200 bg-white text-[12px] font-bold text-slate-700 transition hover:border-blue-200 hover:bg-blue-50/60 focus:outline-none focus:ring-4 focus:ring-blue-500/10">
                <Workflow size={16} className="text-blue-700" /> Open interactive GST demo
              </button>

              <div className="mt-7 flex items-start gap-2.5 rounded-xl border border-amber-100 bg-amber-50/70 p-3.5">
                <LockKeyhole size={15} className="mt-0.5 shrink-0 text-amber-700" />
                <p className="text-[10.5px] leading-[1.65] text-amber-900/80">
                  <strong className="font-bold">Demo environment.</strong> This entry screen does not verify user identity. Use synthetic data only; production authentication must be connected before handling real client information.
                </p>
              </div>
            </div>
            <div className="border-t border-slate-100 bg-slate-50/80 px-7 py-4 text-center sm:px-9">
              <p className="text-[10px] text-slate-400">CA360 AI · One Workspace. Smarter CA Practice.</p>
            </div>
          </div>
          <p className="mt-5 text-center text-[10px] text-slate-400">Built for responsible, evidence-led Chartered Accountancy workflows.</p>
        </motion.div>
      </section>
    </main>
  );
}
