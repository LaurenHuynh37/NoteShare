import type { ReactNode } from "react";

interface NoticeProps {
  title: string;
  children?: ReactNode;
  action?: ReactNode;
  // "alert" for failures, so screen readers announce them straight away.
  tone?: "calm" | "alert";
}

// The one shape for "nothing here", "couldn't load" and "not found": say
// what is going on, then offer the next step.
export function Notice({ title, children, action, tone = "calm" }: NoticeProps) {
  return (
    <section className="notice" role={tone === "alert" ? "alert" : undefined}>
      <h2>{title}</h2>
      {children && <p>{children}</p>}
      {action}
    </section>
  );
}
