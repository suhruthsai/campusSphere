// BrandMark — the CampusSphere logo: a flat tile in the solid brand colour with the campus icon, and a one-colour wordmark
import { Building2 } from 'lucide-react';

export default function BrandMark({ size = 40, wordmark = true, sub, className = '' }) {
  return (
    <span className={`inline-flex items-center gap-3 ${className}`}>
      <span className="grid shrink-0 place-items-center rounded-lg text-white"
        style={{ width: size, height: size, background: 'var(--brand-solid)' }}>
        <Building2 size={Math.round(size * 0.55)} strokeWidth={2} />
      </span>
      {wordmark && (
        <span className="min-w-0 leading-tight">
          <span className="block font-display text-[17px] font-bold tracking-tight" style={{ color: 'var(--text)' }}>
            CampusSphere
          </span>
          {sub && <span className="block truncate text-[11px]" style={{ color: 'var(--text-3)' }}>{sub}</span>}
        </span>
      )}
    </span>
  );
}
