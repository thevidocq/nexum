import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";

/** Integration plugins and instances (the Mentis plugin model, shared): types and queries. */
export interface SchemaProp {
  type?: "string" | "boolean" | "integer";
  title?: string;
  description?: string;
  default?: string | boolean | number;
  enum?: string[];
  enumLabels?: string[];
  multiline?: boolean;
  format?: string;
  maxLength?: number;
  secret?: boolean;
  showIf?: Record<string, string>;
}

export interface IntegrationOperation { name: string; label: string; description: string; returns: string; params: Record<string, string> }

export interface IntegrationPlugin {
  name: string; label: string; type: string; vendor: string; version: string; description: string;
  operations: IntegrationOperation[];
  config_schema?: { properties: Record<string, SchemaProp>; required: string[] };
  enabled?: boolean; instances?: number;
}

export interface Integration {
  id: string; plugin: string; product: string; type: string | null; name: string;
  config: ConfigValues; secrets_set: Record<string, boolean>; enabled: boolean; available: boolean;
  version: number; updated_at: string;
}

export interface LookupRecord {
  kind: string; id: string; title: string; url: string | null; fields: Record<string, string>; text: string | null;
  updated: string | null; links: Record<string, string>; more?: boolean;
}

export type ConfigValues = Record<string, string | boolean | number>;

export const orgBase = (orgId: string) => `/api/v1/organizations/${orgId}/integrations`;

export function useOrganizationIntegrations(orgId: string) {
  return useQuery({
    queryKey: ["integrations", orgId],
    queryFn: () => api.get<{ plugins: IntegrationPlugin[]; integrations: Integration[] }>(orgBase(orgId)),
  });
}
