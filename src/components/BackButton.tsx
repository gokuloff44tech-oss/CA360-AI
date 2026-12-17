import { ArrowLeft } from 'lucide-react';
import { useLocation, useNavigate } from 'react-router-dom';

interface BackButtonProps {
  fallback?: string;
  label?: string;
}

export default function BackButton({ fallback = '/app', label = 'Back' }: BackButtonProps) {
  const navigate = useNavigate();
  const location = useLocation();

  const handleBack = () => {
    const previous = (location.state as { from?: unknown } | null)?.from;
    if (
      typeof previous === 'string' &&
      /^\/(?!\/)/.test(previous) &&
      previous !== location.pathname + location.search
    ) {
      navigate(previous, { replace: true });
    } else {
      navigate(fallback, { replace: true });
    }
  };

  return (
    <button
      type="button"
      onClick={handleBack}
      aria-label={label}
      className="inline-flex items-center gap-2 rounded-[10px] border border-ink-200 dark:border-navy-600
        bg-white dark:bg-navy-800 px-3.5 h-9 text-[13px] font-medium text-ink-600 dark:text-ink-200
        shadow-soft transition hover:bg-ink-100 dark:hover:bg-navy-700"
    >
      <ArrowLeft size={15} />
      {label}
    </button>
  );
}
