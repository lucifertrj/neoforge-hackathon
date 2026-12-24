const Icon = ({ d }: { d: string }) => (
  <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="square" aria-hidden="true"><path d={d} /></svg>
);
export const ArrowRight = () => <Icon d="M4 12h15M13 6l6 6-6 6" />;
export const ArrowLeft = () => <Icon d="M20 12H5M11 6l-6 6 6 6" />;
export const Close = () => <Icon d="M6 6l12 12M18 6L6 18" />;
export const Out = () => <Icon d="M10 5H5v14h14v-5M14 5h5v5M19 5l-8 8" />;
export const Down = () => <Icon d="M6 9l6 6 6-6" />;
export const Clock = () => <Icon d="M12 7v5l3 2M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0z" />;
export const Sun = () => <Icon d="M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 2v2M12 20v2M4 12H2M22 12h-2M5 5l1.4 1.4M17.6 17.6L19 19M19 5l-1.4 1.4M6.4 17.6L5 19" />;
export const Moon = () => <Icon d="M20 14.5A8.5 8.5 0 0 1 9.5 4 8.5 8.5 0 1 0 20 14.5z" />;
export const Logo = () => (
  <svg viewBox="0 0 32 32" width="32" height="32" aria-hidden="true">
    <rect width="32" height="32" rx="7" fill="var(--ink)" /><path d="M10 11v6a4 4 0 0 0 4 4h5" fill="none" stroke="var(--bg)" strokeWidth="3" />
    <circle cx="10" cy="9.5" r="3.5" fill="var(--bg)" /><path d="M18 17h7v7h-7z" fill="var(--bg)" />
  </svg>
);
