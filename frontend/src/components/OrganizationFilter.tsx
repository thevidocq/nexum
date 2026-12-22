import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Popover } from "./FilterMenu";
import { Icon } from "./Icon";
import type { OrgPool } from "./pools";

interface Props {
  organizations: { id: string; name: string }[];
  pools: OrgPool[];
  orgId: string;
  poolId: string;
  onAll: () => void;
  onOrg: (id: string) => void;
  onPool: (id: string) => void;
  onNewPool: () => void;
  onEditPool: (p: OrgPool) => void;
}

/** The organizations of a pool the user sees: one deleted or taken out of their scope no longer counts. */
const size = (p: OrgPool, organizations: Props["organizations"]) => organizations.filter((o) => p.organization_ids.includes(o.id)).length;

/** The organization filter: all, one organization, or a personal pool (a named set of organizations). */
export function OrganizationFilter(props: Props) {
  const { t } = useTranslation();
  const pool = props.pools.find((p) => p.id === props.poolId);
  const org = props.organizations.find((o) => o.id === props.orgId);
  return (
    <Popover label={t("alarm.organization")} active={!!props.poolId || !!props.orgId}
      value={<><span className="filter-name">{pool?.name ?? org?.name ?? t("alarms.all_f")}</span>
        {pool && <span className="filter-count">{size(pool, props.organizations)}</span>}</>}>
      {(close) => <OrganizationMenu {...props} close={close} />}
    </Popover>
  );
}

/** The open menu: search on top, pools before the organizations, "New pool" always in view at the bottom. */
function OrganizationMenu({ organizations, pools, orgId, poolId, onAll, onOrg, onPool, onNewPool, onEditPool, close }: Props & { close: () => void }) {
  const { t } = useTranslation();
  const [find, setFind] = useState("");
  const term = find.trim().toLowerCase();
  const match = (x: { name: string }) => x.name.toLowerCase().includes(term);
  const shownPools = pools.filter(match);
  const shownOrgs = organizations.filter(match);
  const item = (selected: boolean, extra = "") => ({ type: "button" as const, role: "menuitemradio", "aria-checked": selected,
    className: `filter-item${extra}${selected ? " selected" : ""}` });
  return (
    <div className="org-menu">
      <div className="filter-find">
        {/* With a pointer only: on a phone the keyboard would cover the list. */}
        <input className="input" type="search" autoFocus={window.matchMedia("(hover: hover)").matches} value={find}
          onChange={(e) => setFind(e.target.value)} placeholder={t("pools.find")} aria-label={t("pools.find")} />
      </div>
      <div className="org-menu-list">
        {!term && (
          <button {...item(!orgId && !poolId)} onClick={() => { onAll(); close(); }}><span>{t("alarms.all_organizations")}</span></button>
        )}
        {shownPools.length > 0 && <>
          {!term && <div className="filter-sep" role="separator" />}
          <div className="filter-group">{t("pools.heading")}</div>
          {shownPools.map((p) => (
            <div key={p.id} className="filter-check">
              <button {...item(p.id === poolId, " pool-pick")} onClick={() => { onPool(p.id); close(); }}>
                <span className="filter-name">{p.name}</span><span className="filter-count">{size(p, organizations)}</span>
              </button>
              <button type="button" className="filter-only pool-edit" aria-label={`${t("pools.edit")}: ${p.name}`} title={t("pools.edit")}
                onClick={() => { onEditPool(p); close(); }}><Icon name="pencil" size={14} /></button>
            </div>
          ))}
        </>}
        {shownOrgs.length > 0 && <>
          {(!term || shownPools.length > 0) && <div className="filter-sep" role="separator" />}
          <div className="filter-group">{t("nav.organizations")}</div>
          {shownOrgs.map((o) => (
            <button key={o.id} {...item(o.id === orgId)} onClick={() => { onOrg(o.id); close(); }}><span>{o.name}</span></button>
          ))}
        </>}
        {term && !shownPools.length && !shownOrgs.length && <div className="filter-none">{t("pools.none_found")}</div>}
      </div>
      <div className="filter-foot"><button type="button" onClick={() => { onNewPool(); close(); }}>+ {t("pools.new")}</button></div>
    </div>
  );
}
