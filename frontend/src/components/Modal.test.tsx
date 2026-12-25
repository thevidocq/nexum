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

it("closes with Escape wherever the focus is, the dialog in front first, and keeps Tab inside", () => {
  const outer = vi.fn(), inner = vi.fn();
  const root = createRoot(document.body.appendChild(document.createElement("div")));
  const show = (both: boolean) => act(() => root.render(<>
    <button id="behind">Behind</button>
    <Modal title="Outer" onClose={outer}><input id="field" /><button id="last">Last</button></Modal>
    {both && <Modal title="Inner" onClose={inner}><input /></Modal>}</>));
  const key = (k: string, shiftKey = false) => (document.activeElement ?? document.body).dispatchEvent(
    new KeyboardEvent("keydown", { key: k, shiftKey, bubbles: true, cancelable: true }));
  show(true);
  (document.activeElement as HTMLElement).blur(); // a click on the dialog's text
  key("Escape");
  expect([inner.mock.calls.length, outer.mock.calls.length]).toEqual([1, 0]);
  show(false);
  document.getElementById("last")!.focus();
  key("Tab");
  expect(document.activeElement!.getAttribute("aria-label")).toBeTruthy(); // the close button, first of the dialog
  key("Tab", true);
  expect(document.activeElement!.id).toBe("last");
  key("Escape");
  expect(outer).toHaveBeenCalledOnce();
  act(() => root.unmount());
});

it("closes with a click outside, not with the second press of a double click", () => {
  const close = vi.fn();
  const root = createRoot(document.body.appendChild(document.createElement("div")));
  act(() => root.render(<Modal title="Link" onClose={close}>text</Modal>));
  const press = (detail: number) => document.querySelector(".modal-backdrop")!.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, detail }));
  press(2);
  expect(close).not.toHaveBeenCalled();
  press(1);
  expect(close).toHaveBeenCalledOnce();
  act(() => root.unmount());
});
