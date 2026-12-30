import type { QueryClient } from "@tanstack/react-query";
import { ApiError } from "../../api/client";
import { readAgain } from "../../components/readAgain";

/** A case changed meanwhile (409: an alarm grouped in, another main alarm) or gone (404: merged, dissolved): it is read
 *  again, so a retry uses its new version, and the page of one that is gone closes. */
export function staleCase(qc: QueryClient, e: Error): void {
  if (e instanceof ApiError && (e.status === 409 || e.status === 404)) void readAgain(qc);
}
