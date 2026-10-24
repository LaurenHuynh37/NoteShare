import type { AnchorHTMLAttributes } from "react";
import { navigate } from "../route";

interface LinkProps extends AnchorHTMLAttributes<HTMLAnchorElement> {
  to: string;
}

// A real <a href>, so "open in new tab" and copy-link still work, but a
// plain click moves around inside the app without reloading the page.
export function Link({ to, onClick, ...rest }: LinkProps) {
  return (
    <a
      href={to}
      onClick={(event) => {
        onClick?.(event);
        const plainClick =
          event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey;
        if (event.defaultPrevented || !plainClick) return;
        event.preventDefault();
        navigate(to);
      }}
      {...rest}
    />
  );
}
