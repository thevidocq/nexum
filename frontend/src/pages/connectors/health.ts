import type { Connector, Health } from "../../api/types";

/** The health shown for a source: disabled when switched off, else the state written by the workers. */
export function health(c: Connector): Health {
  return c.enabled ? c.state?.health ?? "unknown" : "disabled";
}
