// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import i18n from "../../i18n";
import { ApproveCaseDialog } from "./ApproveCaseDialog";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

async function shown(later: string[], unseen: string[]) {
  await i18n.changeLanguage("en");
  const root = createRoot(document.body.appendChild(document.createElement("div")));
  const onApprove = vi.fn(), onAnalyse = vi.fn();
  await act(async () => root.render(<ApproveCaseDialog later={later} unseen={unseen} outcome="true_positive_malicious" approveLabel="Approve and close"
    pending={false} error={null} onApprove={onApprove} onAnalyse={onAnalyse} onClose={() => {}} />));
  const text = document.body.textContent ?? "";
  const buttons = [...document.querySelectorAll("button")];
  act(() => buttons.find((b) => b.textContent === "Approve and close")!.click());
  act(() => buttons.find((b) => b.textContent === "Analyse the case again")!.click());
  act(() => root.unmount());
  document.body.innerHTML = "";
  return { text, onApprove, onAnalyse };
}

it("says which alarms nobody analysed and with which outcome they are closed", async () => {
  const { text, onApprove, onAnalyse } = await shown([], ["#1584", "#1608", "#1630"]);
  expect(text).toContain("Alarms not analysed");
  expect(text).toMatch(/#1584, #1608,? and #1630 were linked/);
  expect(text).toContain("True positive – malicious");
  expect(text).not.toContain("the case stays open");
  expect(onApprove).toHaveBeenCalledOnce();
  expect(onAnalyse).toHaveBeenCalledOnce();
});

it("says both when others arrived after the verdict", async () => {
  const { text } = await shown(["#9"], ["#8"]);
  expect(text).toContain("#8 was linked");
  expect(text).toContain("#9 is not included in the verdict");
  expect(text).toContain("the case stays open");
});
