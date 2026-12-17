export function Logo({ size = 32, dark = false }: { size?: number; dark?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2.5 select-none">
      <svg width={size} height={size} viewBox="0 0 40 40" fill="none" aria-hidden>
        <circle
          cx="20" cy="20" r="15.5"
          stroke={dark ? '#9DB7E0' : '#0B1739'}
          strokeWidth="3.4"
          strokeLinecap="round"
          strokeDasharray="81 17"
          transform="rotate(-50 20 20)"
        />
        <circle cx="20" cy="20" r="15.5" stroke="#2563EB" strokeOpacity=".18" strokeWidth="3.4" />
        <path d="M13.2 20.6l4.6 4.6 9.4-10.4" stroke="#2563EB" strokeWidth="3.4" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      <span className={`font-bold tracking-tight ${dark ? 'text-white' : 'text-navy-900'}`} style={{ fontSize: size * 0.52 }}>
        CA360 <span className="text-primary-500">AI</span>
      </span>
    </span>
  );
}
