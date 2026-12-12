import { Check, Circle } from "lucide-react";
import { cn } from "../lib/format";

export interface PasswordRule {
  id: string;
  label: string;
  ok: boolean;
  optional?: boolean;
}

/** Mirrors the server policy in `backend/app/security.py` and the request schema. */
export function passwordRules(password: string): PasswordRule[] {
  return [
    { id: "length", label: "At least 10 characters", ok: password.length >= 10 },
    { id: "upper", label: "An uppercase letter", ok: /[A-Z]/.test(password) },
    { id: "lower", label: "A lowercase letter", ok: /[a-z]/.test(password) },
    { id: "digit", label: "A digit", ok: /\d/.test(password) },
    { id: "symbol", label: "A symbol (recommended)", ok: /[^A-Za-z0-9]/.test(password), optional: true },
  ];
}

export function passwordScore(password: string): number {
  // Only the four required rules count towards the score.
  return passwordRules(password).filter((rule) => !rule.optional && rule.ok).length;
}

const SCORE_META = [
  { label: "Too weak", tone: "bg-critical", text: "text-critical" },
  { label: "Too weak", tone: "bg-critical", text: "text-critical" },
  { label: "Too weak", tone: "bg-critical", text: "text-critical" },
  { label: "Needs work", tone: "bg-warning", text: "text-warning" },
  { label: "Strong", tone: "bg-success", text: "text-success" },
];

/**
 * Live password guidance. It prevents the most common registration failure
 * (a short password rejected with a generic "payload is invalid") by showing
 * exactly which policy rule is unmet before the request is sent.
 */
export function PasswordMeter({ password }: { password: string }) {
  const rules = passwordRules(password);
  const required = rules.filter((rule) => !rule.optional);
  const met = required.filter((rule) => rule.ok).length;
  const complete = met === required.length;
  const hasSymbol = rules.find((rule) => rule.id === "symbol")?.ok ?? false;
  const meta = complete && hasSymbol ? SCORE_META[4] : SCORE_META[met];

  return (
    <div className="mt-2 rounded-lg border border-white/55 bg-white/40 px-3 py-2.5 backdrop-blur-sm">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-1" aria-hidden>
          {[0, 1, 2, 3].map((i) => (
            <span
              key={i}
              className={cn(
                "h-1.5 w-7 rounded-full transition-colors duration-300",
                i < met ? meta.tone : "bg-white/80 ring-1 ring-inset ring-slate-300/40",
              )}
            />
          ))}
        </div>
        <span
          className={cn("text-[10.5px] font-semibold", meta.text)}
          role="status"
          aria-live="polite"
        >
          {password ? meta.label : "Password strength"}
        </span>
      </div>
      <ul className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1" aria-label="Password requirements">
        {rules.map((rule) => (
          <li
            key={rule.id}
            className={cn(
              "flex items-center gap-1 text-[10.5px]",
              rule.ok ? "text-success" : rule.optional ? "text-storm/70" : "text-storm/85",
            )}
          >
            {rule.ok ? (
              <Check className="h-3 w-3 shrink-0" aria-hidden />
            ) : (
              <Circle className="h-2.5 w-2.5 shrink-0 text-storm/35" aria-hidden />
            )}
            <span>{rule.label}</span>
            <span className="sr-only">{rule.ok ? "(met)" : "(not met)"}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
