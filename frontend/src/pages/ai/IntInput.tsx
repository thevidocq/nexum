import { useEffect, useRef, useState, type InputHTMLAttributes } from "react";

/** A whole-number settings field. What is typed is kept as text, so the field can be cleared and retyped; the
 *  value changes only on a whole number (decimals are cut off), and a field left empty shows the value again when it
 *  loses focus (never 0 by accident, nor a digit left while clearing it) and stops the form until then. */
export function IntInput({ value, onChange, className = "input mono num", ...props }: Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange" | "type"> & {
  value: number; onChange: (n: number) => void;
}) {
  const [text, setText] = useState(String(value));
  const before = useRef(value);  // when it got the focus, or since what was typed was saved
  const typed = useRef(value);
  useEffect(() => { setText(String(value)); if (typed.current !== value) before.current = value; }, [value]);
  return (
    <input {...props} className={className} type="number" step={1} required value={text}
      onFocus={() => { before.current = value; }}
      onChange={(e) => {
        setText(e.target.value);
        const n = Number.parseInt(e.target.value, 10);
        if (!Number.isNaN(n)) { typed.current = n; onChange(n); }
      }}
      onBlur={(e) => {
        const back = e.target.value === "" ? before.current : value;
        setText(String(back));
        if (back !== value) onChange(back);
      }} />
  );
}
