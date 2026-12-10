export default function BrandMark({ className = "h-9 w-9" }: { className?: string }) {
  return (
    <svg viewBox="0 0 64 64" role="img" aria-label="Clarity" className={className}>
      <rect width="64" height="64" rx="15" fill="#047857" />
      <circle cx="32" cy="32" r="18.5" fill="none" stroke="#ffffff" strokeWidth="5" />
      <path
        d="M32 19.5Q34 30 44.5 32Q34 34 32 44.5Q30 34 19.5 32Q30 30 32 19.5Z"
        fill="#ffffff"
      />
    </svg>
  );
}
