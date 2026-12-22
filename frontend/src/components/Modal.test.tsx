// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { Modal } from "./Modal";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

it("submits a dialog opened inside a form, and only the dialog", () => {
  const page = vi.fn(), dialog = vi.fn();
  const host = document.body.appendChild(document.createElement("div"));
  const root = createRoot(host);
  act(() => root.render(
    <form onSubmit={(e) => { e.preventDefault(); page(); }}>
      <Modal title="Model" onClose={() => undefined} footer={<button type="submit" form="inner">Save</button>}>
        <form id="inner" onSubmit={(e) => { e.preventDefault(); dialog(); }}><input name="x" /></form>
      </Modal>
    </form>));
  const inner = document.getElementById("inner")!;
  expect(inner.parentElement!.closest("form")).toBeNull();
  const event = new Event("submit", { bubbles: true, cancelable: true });
  act(() => { inner.dispatchEvent(event); });
  expect(event.defaultPrevented).toBe(true); // else the browser reloads the page
  expect(dialog).toHaveBeenCalledOnce();
  expect(page).not.toHaveBeenCalled();
  act(() => root.unmount());
  host.remove();
});
