interface LoadingStateProps {
  label?: string;
}

export function LoadingState({ label = "불러오는 중" }: LoadingStateProps) {
  return (
    <div role="status" aria-live="polite" className="flex items-center gap-3 p-6 text-ink-muted">
      <span className="size-2.5 animate-pulse rounded-full bg-ink-muted" aria-hidden />
      <span>{label}…</span>
    </div>
  );
}
