import { useEffect, useState, type InputHTMLAttributes } from "react";

/** A whole-number settings field. What is typed is kept as text, so the field can be cleared and retyped; the
 *  value changes only on a whole number (decimals are cut off), and a field left empty shows the value again when it
 *  loses focus (never 0 by accident). */
export function IntInput({ value, onChange, ...props }: Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange" | "type"> & {
  value: number; onChange: (n: number) => void;
}) {
  const [text, setText] = useState(String(value));
  useEffect(() => { setText(String(value)); }, [value]);
  return (
    <input {...props} className="input mono num" type="number" step={1} value={text}
      onChange={(e) => {
        setText(e.target.value);
        const n = Number.parseInt(e.target.value, 10);
        if (!Number.isNaN(n)) onChange(n);
      }}
      onBlur={() => setText(String(value))} />
  );
}
