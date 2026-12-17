import {
  BarChart3, Bot, Building2, CalendarDays, ChevronLeft, ChevronRight, FileText,
  LayoutDashboard, LifeBuoy, ListTodo, Settings, ShieldCheck, ScrollText,
  Scale, X,
} from 'lucide-react';
import { useState } from 'react';
import { NavLink, useNavigate } from 'react-router-dom';
import { Logo } from '@/components/Logo';
import { useStore } from '@/store/useStore';

const NAV = [
  {
    section: 'Workspace',
    items: [
      { to: '/app', label: 'Dashboard', icon: LayoutDashboard, end: true },
      { to: '/app/clients', label: 'Clients', icon: Building2 },
      { to: '/app/documents', label: 'Document Hub', icon: FileText },
      { to: '/app/gst', label: 'GST Reconciliation', icon: Scale },
      { to: '/app/audit', label: 'Audit & Verification', icon: ShieldCheck },
    ],
  },
  {
    section: 'Intelligence',
    items: [
      { to: '/app/assistant', label: 'CA360 Assistant', icon: Bot },
      { to: '/app/regulatory', label: 'Regulatory Updates', icon: ScrollText },
      { to: '/app/calendar', label: 'Compliance Calendar', icon: CalendarDays },
    ],
  },
  {
    section: 'Management',
    items: [
      { to: '/app/tasks', label: 'Tasks & Workflow', icon: ListTodo },
      { to: '/app/reviews', label: 'Review Queue', icon: ShieldCheck },
      { to: '/app/reports', label: 'Reports', icon: BarChart3 },
      { to: '/app/activity', label: 'Activity Log', icon: ScrollText },
    ],
  },
];

export function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const [collapsed, setCollapsed] = useState(false);
  const navigate = useNavigate();
  const demoMode = true;

  const item = (to: string, label: string, Icon: typeof LayoutDashboard, end = false) => (
    <NavLink
      key={to}
      to={to}
      end={end}
      onClick={onNavigate}
      className={({ isActive }) =>
        `flex items-center gap-3 rounded-[10px] px-3 py-2 text-[13px] font-medium transition-all duration-150 ${
          isActive
            ? 'bg-white/10 text-white'
            : 'text-navy-200 hover:bg-white/5 hover:text-white'
        }`
      }
      title={collapsed ? label : undefined}
    >
      <Icon size={17} className="shrink-0" />
      {!collapsed && <span className="truncate">{label}</span>}
    </NavLink>
  );

  return (
    <aside
      className={`h-full bg-navy-900 text-white flex flex-col transition-[width] duration-200 ${
        collapsed ? 'w-[68px]' : 'w-[248px]'
      }`}
    >
      <div className="flex items-center justify-between px-4 h-16 shrink-0">
        <button
          onClick={() => { navigate('/app'); onNavigate?.(); }}
          className="flex items-center"
          aria-label="CA360 AI home"
        >
          {!collapsed ? <Logo size={26} dark /> : (
            <svg width="26" height="26" viewBox="0 0 40 40" fill="none">
              <circle cx="20" cy="20" r="15.5" stroke="#9DB7E0" strokeWidth="3.4" strokeLinecap="round" strokeDasharray="81 17" transform="rotate(-50 20 20)" />
              <path d="M13.2 20.6l4.6 4.6 9.4-10.4" stroke="#2563EB" strokeWidth="3.4" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          )}
        </button>
        {!collapsed && (
          <button onClick={() => setCollapsed(true)} className="p-1.5 rounded-lg text-navy-300 hover:text-white hover:bg-white/10" aria-label="Collapse sidebar">
            <ChevronLeft size={16} />
          </button>
        )}
      </div>
      {collapsed && (
        <button onClick={() => setCollapsed(false)} className="self-center p-1.5 rounded-lg text-navy-300 hover:text-white hover:bg-white/10 mb-1" aria-label="Expand sidebar">
          <ChevronRight size={16} />
        </button>
      )}
      <nav className="flex-1 overflow-y-auto px-3 pb-4 space-y-4">
        {NAV.map(section => (
          <div key={section.section}>
            {!collapsed && (
              <div className="px-3 pb-1.5 pt-2 text-[10px] font-bold uppercase tracking-widest text-navy-300/70">
                {section.section}
              </div>
            )}
            <div className="space-y-0.5">
              {section.items.map(i => item(i.to, i.label, i.icon, 'end' in i && i.end))}
            </div>
          </div>
        ))}
      </nav>
      <div className="border-t border-white/10 px-3 py-3 space-y-0.5">
        {item('/app/settings', 'Settings', Settings)}
        {item('/app/help', 'Help', LifeBuoy)}
        {!collapsed && demoMode && (
          <div className="mx-1 mt-2 rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-[11px] text-navy-200">
            <span className="inline-flex items-center gap-1.5 font-semibold text-white">
              <span className="h-1.5 w-1.5 rounded-full bg-amber-400 animate-pulse" />
              Demo workspace
            </span>
            <div className="mt-0.5">Synthetic data only</div>
          </div>
        )}
      </div>
    </aside>
  );
}

export function MobileNav() {
  const links = [
    { to: '/app', label: 'Home', icon: LayoutDashboard, end: true },
    { to: '/app/clients', label: 'Clients', icon: Building2, end: false },
    { to: '/app/assistant', label: 'Assistant', icon: Bot, end: false },
    { to: '/app/documents', label: 'Documents', icon: FileText, end: false },
  ];
  return (
    <nav className="lg:hidden fixed bottom-0 inset-x-0 z-40 bg-white dark:bg-navy-800 border-t border-ink-200 dark:border-navy-700 flex no-print">
      {links.map(l => (
        <NavLink
          key={l.to} to={l.to} end={l.end}
          className={({ isActive }) =>
            `flex-1 flex flex-col items-center gap-0.5 py-2 text-[10px] font-medium ${
              isActive ? 'text-primary-500' : 'text-ink-500'
            }`
          }
        >
          <l.icon size={20} />
          {l.label}
        </NavLink>
      ))}
      <button
        onClick={() => {
          const evt = new CustomEvent('ca360:more');
          window.dispatchEvent(evt);
        }}
        className="flex-1 flex flex-col items-center gap-0.5 py-2 text-[10px] font-medium text-ink-500"
      >
        <ListTodo size={20} />
        More
      </button>
    </nav>
  );
}

export function MoreSheet({ open, onClose }: { open: boolean; onClose: () => void }) {
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 lg:hidden no-print">
      <div className="absolute inset-0 bg-navy-900/40" onClick={onClose} />
      <div className="absolute bottom-0 inset-x-0 bg-white dark:bg-navy-800 rounded-t-2xl p-4 pb-8 animate-fade-in">
        <div className="flex items-center justify-between mb-3">
          <span className="font-semibold text-ink-900 dark:text-white">More</span>
          <button onClick={onClose} className="btn-ghost !px-2"><X size={17} /></button>
        </div>
        <div className="grid grid-cols-2 gap-2">
          {NAV.flatMap(s => s.items).map(i => (
            <NavLink
              key={i.to} to={i.to}
              onClick={onClose}
              className="flex items-center gap-2 rounded-[10px] border border-ink-200 dark:border-navy-600 px-3 py-2.5 text-[13px] font-medium text-ink-900 dark:text-white"
            >
              <i.icon size={16} className="text-primary-500" />
              {i.label}
            </NavLink>
          ))}
          <NavLink to="/app/settings" onClick={onClose} className="flex items-center gap-2 rounded-[10px] border border-ink-200 dark:border-navy-600 px-3 py-2.5 text-[13px] font-medium text-ink-900 dark:text-white">
            <Settings size={16} className="text-primary-500" /> Settings
          </NavLink>
          <NavLink to="/app/help" onClick={onClose} className="flex items-center gap-2 rounded-[10px] border border-ink-200 dark:border-navy-600 px-3 py-2.5 text-[13px] font-medium text-ink-900 dark:text-white">
            <LifeBuoy size={16} className="text-primary-500" /> Help
          </NavLink>
        </div>
      </div>
    </div>
  );
}
