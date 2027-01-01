interface ApprovalStampProps {
  variant: "watermark" | "issued" | "rejected";
  size?: number;
}

/** Concentric seal/stamp graphic shared between Login watermark and Notice approval animation. */
export function ApprovalStamp({ variant, size = 180 }: ApprovalStampProps) {
  const isWatermark = variant === "watermark";
  const isIssued = variant === "issued";
  const color = isWatermark
    ? "var(--canvas)"
    : isIssued
    ? "var(--resolved)"
    : "var(--attention)";
  const label = isWatermark
    ? "CASE FILE"
    : isIssued
    ? "ISSUED"
    : "REJECTED";

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 180 180"
      fill="none"
      aria-hidden="true"
    >
      <circle cx="90" cy="90" r="82" stroke={color} strokeWidth="3.5" />
      <circle cx="90" cy="90" r="72" stroke={color} strokeWidth="1.2" strokeDasharray="4 4" />
      <circle cx="90" cy="90" r="52" stroke={color} strokeWidth="1.5" />
      <line x1="28" y1="70" x2="152" y2="70" stroke={color} strokeWidth="1.5" />
      <line x1="28" y1="110" x2="152" y2="110" stroke={color} strokeWidth="1.5" />
      <text
        x="90"
        y="96"
        textAnchor="middle"
        fill={color}
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: isWatermark ? "18px" : "22px",
          fontWeight: 500,
          letterSpacing: "0.14em",
        }}
      >
        {label}
      </text>
      <text
        x="90"
        y="52"
        textAnchor="middle"
        fill={color}
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: "9px",
          letterSpacing: "0.18em",
        }}
      >
        RETURNSENSE
      </text>
      <text
        x="90"
        y="134"
        textAnchor="middle"
        fill={color}
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: "9px",
          letterSpacing: "0.16em",
        }}
      >
        AUDIT RECORD
      </text>
    </svg>
  );
}
