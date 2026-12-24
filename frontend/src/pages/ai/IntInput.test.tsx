// @vitest-environment jsdom
import { act, useState } from "react";
import { createRoot } from "react-dom/client";
import { expect, it } from "vitest";
import { IntInput } from "./IntInput";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

it("a field cleared and left keeps its value, never 0", () => {
  let now = 24;
  const Field = () => { const [n, set] = useState(24); now = n; return <IntInput className="input" value={n} onChange={set} />; };
  const host = document.body.appendChild(document.createElement("div"));
  const root = createRoot(host);
  act(() => root.render(<Field />));
  const input = host.querySelector("input")!;
  const type = (v: string) => act(() => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, v);
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
  act(() => input.focus());
  type("2"); type("");
  expect(input.checkValidity()).toBe(false);  // the form does not go
  act(() => input.blur());
  expect([input.value, now]).toEqual(["24", 24]);
  act(() => root.unmount());
});
