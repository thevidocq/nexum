import type { Severity } from "../../api/types";

/** GET /alarms/{id}/relations: each entity of the alarm with how many other alarms it is in (same organization, last `days`). */
export interface AlarmRelations { days: number; entities: { type: string; value: string; alarms: number }[] }

/** GET /alarms/{id}/relations/alarms?value=: the other alarms with that entity, the first ones of `total`. */
export interface AlarmsOfEntity { total: number; items: RelatedAlarm[] }
export interface RelatedAlarm {
  id: string; ref: string | null; title: string; severity: Severity; state: string; first_event_at: string;
  case: { id: string; ref: string } | null;
  /** The entities the two alarms have in common, as this one writes them. */
  shared: { type: string; value: string }[];
}
