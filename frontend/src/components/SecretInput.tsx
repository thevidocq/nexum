import type { InputHTMLAttributes } from "react";

/** A write-only secret. When one is stored, the field shows it masked (as the server returns it,
 *  e.g. ••••••••3f9a); typing replaces it, leaving the field empty keeps it. */
export function SecretInput({ hint, className = "", ...rest }: { hint?: string | null } & InputHTMLAttributes<HTMLInputElement>) {
  return (
    <input {...rest} type="password" autoComplete="new-password" spellCheck={false}
      className={`input mono${hint ? " secret-set" : ""} ${className}`} placeholder={hint ?? rest.placeholder} />
  );
}
