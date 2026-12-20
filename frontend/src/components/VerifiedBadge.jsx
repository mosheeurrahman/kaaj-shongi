export default function VerifiedBadge() {
  return (
    <svg role="img" aria-label="Verified provider" viewBox="0 0 20 20" width="1em" height="1em"
      style={{ verticalAlign: "-0.12em", marginInlineStart: "0.25em", flexShrink: 0 }}>
      <title>Verified provider</title>
      <circle cx="10" cy="10" r="10" fill="var(--color-verified)" />
      <path d="m5.5 10 3 3 6-6" stroke="var(--color-white)" strokeWidth="2.2" fill="none"
        strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
