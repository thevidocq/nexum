import type { QueryClient } from "@tanstack/react-query";
import { ApiError } from "../api/client";

/** `onError` of a form's save: the item was changed meanwhile by someone else (409), so its list is read again. The open
 *  form keeps what is written and is still refused; opened again, it starts from the item as it is now. */
export function readAgainOnConflict(qc: QueryClient, ...keys: unknown[][]) {
  return (e: Error) => {
    if (e instanceof ApiError && e.status === 409) for (const queryKey of keys) void qc.invalidateQueries({ queryKey });
  };
}
