interface PanelErrorProps {
  message?: string;
  onRetry: () => void;
}

export function PanelError({
  message = "Couldn't load this",
  onRetry,
}: PanelErrorProps) {
  return (
    <div className="panel-error" role="alert">
      <span>{message}</span>
      <button type="button" className="text-action" onClick={onRetry}>
        Retry
      </button>
    </div>
  );
}

export function SkeletonBlock({
  width = "100%",
  height = 16,
  radius,
}: {
  width?: string | number;
  height?: string | number;
  radius?: string;
}) {
  return (
    <div
      className="skeleton"
      style={{
        width,
        height,
        borderRadius: radius,
      }}
      aria-hidden="true"
    />
  );
}
