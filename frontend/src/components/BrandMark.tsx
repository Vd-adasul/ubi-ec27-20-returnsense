interface BrandMarkProps {
  size?: number;
  tone?: "ink" | "canvas";
}

/** Case-file brand mark: precision magnifying lens over a return-loop arrow. */
export function BrandMark({ size = 28, tone = "ink" }: BrandMarkProps) {
  const stroke = tone === "canvas" ? "var(--canvas)" : "var(--ink)";
  const accent = tone === "canvas" ? "var(--canvas)" : "var(--evidence)";

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 32 32"
      fill="none"
      aria-hidden="true"
    >
      <circle cx="14" cy="14" r="8.5" stroke={stroke} strokeWidth="2" />
      <line
        x1="20.2"
        y1="20.2"
        x2="27"
        y2="27"
        stroke={stroke}
        strokeWidth="2.4"
        strokeLinecap="round"
      />
      <path
        d="M17.4 11.6H11.4M11.4 11.6L13.8 9.2M11.4 11.6L13.8 14"
        stroke={accent}
        strokeWidth="1.9"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path
        d="M10.8 16.8H16.8"
        stroke={stroke}
        strokeWidth="1.6"
        strokeLinecap="round"
        strokeOpacity="0.6"
      />
    </svg>
  );
}
