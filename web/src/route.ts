// A tiny router. The address bar IS the state: we read location.pathname,
// and navigating pushes a new entry onto the browser's history. That is all
// a router really is, so there is no library to learn here.
//
// Because the route comes straight from the address bar, a signed-out
// visitor who opens /notes/<id> sees the log-in screen and, once logged in,
// lands on that same note -- nothing needs to remember where they were going.

import { useEffect, useState } from "react";

export type Route =
  | { name: "home" }
  | { name: "new" }
  | { name: "note"; id: string }
  | { name: "edit"; id: string }
  | { name: "admin" }
  | { name: "missing" };

export function parseRoute(pathname: string): Route {
  const parts = pathname.split("/").filter(Boolean);
  if (parts.length === 0) return { name: "home" };
  if (parts[0] === "admin" && parts.length === 1) return { name: "admin" };
  if (parts[0] === "notes") {
    if (parts.length === 2 && parts[1] === "new") return { name: "new" };
    if (parts.length === 2) return { name: "note", id: parts[1] };
    if (parts.length === 3 && parts[2] === "edit") return { name: "edit", id: parts[1] };
  }
  return { name: "missing" };
}

export function navigate(to: string) {
  history.pushState(null, "", to);
  // pushState is silent, so announce it the same way the Back button does.
  window.dispatchEvent(new PopStateEvent("popstate"));
  window.scrollTo(0, 0);
}

export function useRoute(): Route {
  const [pathname, setPathname] = useState(location.pathname);

  useEffect(() => {
    const update = () => setPathname(location.pathname);
    window.addEventListener("popstate", update);
    return () => window.removeEventListener("popstate", update);
  }, []);

  return parseRoute(pathname);
}
