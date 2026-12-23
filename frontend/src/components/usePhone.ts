import { useSyncExternalStore } from "react";

const QUERY = "(max-width: 760px)";
const subscribe = (changed: () => void) => {
  const m = window.matchMedia(QUERY);
  m.addEventListener("change", changed);
  return () => m.removeEventListener("change", changed);
};

/** A phone-wide window: for what changes in content, not only in layout (that is the style sheet's). */
export const usePhone = () => useSyncExternalStore(subscribe, () => window.matchMedia(QUERY).matches);
