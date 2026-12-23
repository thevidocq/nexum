import { useEffect } from "react";
import { useLocation } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { alarmQueueUrl } from "../pages/alarms/queueState";

/* The lists (alarms, cases) as the user left them in this tab, filters included: where the breadcrumb of a detail page
   and the menu take them back. Per user, so a sign-in with another account starts from its own. */

type List = "/alarms" | "/cases";

const keyOf = (userId: string, list: List) => `nexum.list.${userId}${list}`;

/** Remember the address of the list on screen; off for a list opened from an alarm (its related alarms). */
export function useRememberList(list: List, enabled = true): void {
  const { me } = useAuth();
  const { search } = useLocation();
  const userId = me?.id;
  useEffect(() => {
    if (!enabled || !userId) return;
    try { sessionStorage.setItem(keyOf(userId, list), search); } catch { /* no storage: the saved queue or the plain list */ }
  }, [list, search, enabled, userId]);
}

/** Where to go back to a list: as left in this tab; else, for the alarms, as saved on the account. */
export function useListAddress(): (list: List) => string {
  const { me, can } = useAuth();
  useLocation(); // read again after every navigation
  return (list) => {
    if (!me) return list;
    try {
      const search = sessionStorage.getItem(keyOf(me.id, list));
      if (search !== null) return list + search;
    } catch { /* no storage */ }
    return list === "/alarms" ? alarmQueueUrl(me.alarm_queue_state, can("ai.use")) : list;
  };
}
