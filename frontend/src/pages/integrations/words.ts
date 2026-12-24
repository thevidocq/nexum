import type { TFunction } from "i18next";
import { formatDateTime } from "../../i18n";

/** The plugins write in English, for the agent and for Mentis too: here their words in the user's language. What has no
 *  text of its own (a field of the customer's ticketing, a state of the product) stays as it came. */
const slug = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "");

export const fieldName = (name: string, t: TFunction) => t(`records.f_${slug(name)}`, { defaultValue: name });

const DETECTIONS = /^(\d+) malicious, (\d+) suspicious of (\d+) engines$/;
const DATE = /^\d{4}-\d\d-\d\dT\d\d:\d\d/;

export function fieldValue(value: string, t: TFunction): string {
  const d = DETECTIONS.exec(value);
  if (d) return t("records.detections", { malicious: d[1], suspicious: d[2], total: d[3] });
  if (DATE.test(value) && !Number.isNaN(Date.parse(value))) return formatDateTime(value);
  return t(`records.v_${slug(value)}`, { defaultValue: value });
}

/** The answer of a connection test that went well; one that failed says why, as the product did. */
export const testAnswer = (detail: string, t: TFunction) => (/^Connected\b/.test(detail) ? t("records.connected") : detail);
