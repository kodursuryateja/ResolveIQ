import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Building2,
  CheckCircle2,
  ChevronDown,
  Eye,
  EyeOff,
  KeyRound,
  LockKeyhole,
  Mail,
  ShieldCheck,
  Sparkles,
  UserPlus,
} from "lucide-react";
import { useAuth } from "../lib/auth";
import { ApiError, api } from "../lib/api";
import { Badge, Button, ErrorNotice, Input, Label, Select } from "../components/ui/primitives";
import { JobTitleCombobox } from "../components/JobTitleCombobox";
import { LoginScene } from "../components/LoginScene";
import { PasswordMeter, passwordRules } from "../components/PasswordMeter";
import { cn } from "../lib/format";

interface DemoAccount {
  email: string;
  name: string;
  role: string;
  title: string;
  organisation?: string;
  password: string;
  demonstration: boolean;
}

interface DemoOrg {
  id: string;
  name: string;
  registration_code: string;
}

type Mode = "signin" | "register";

type FieldKey = "name" | "email" | "password" | "organization_code" | "job_title_id" | "custom_job_title";
type FieldErrors = Partial<Record<FieldKey, string>>;

const FIELD_KEYS: FieldKey[] = [
  "name",
  "email",
  "password",
  "organization_code",
  "job_title_id",
  "custom_job_title",
];

/** Turn the API's `body.password` style locations into our form field keys. */
function fieldKeyFromLoc(loc: string): FieldKey | null {
  const suffix = loc.split(".").pop() ?? "";
  return (FIELD_KEYS as string[]).includes(suffix) ? (suffix as FieldKey) : null;
}

function emailLooksValid(value: string): boolean {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value.trim());
}

const ROLE_LABEL: Record<string, string> = {
  customer: "Business user",
  admin: "Administrator",
  responder: "IT responder",
  approver: "Approver",
  vendor: "Vendor",
};

export function LoginPage() {
  const { login, register, session } = useAuth();
  const navigate = useNavigate();
  const prefersReduced = useReducedMotion();
  const [mode, setMode] = useState<Mode>("signin");
  // Never pre-fill credentials: the demonstration chooser (server-provided and
  // clearly labelled) is the only place demo passwords are offered.
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [orgCode, setOrgCode] = useState("RESOLVEIQ-NORTHWIND");
  const [jobTitleId, setJobTitleId] = useState<string | null>(null);
  const [customJobTitle, setCustomJobTitle] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [capsLock, setCapsLock] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [accounts, setAccounts] = useState<DemoAccount[]>([]);
  const [orgs, setOrgs] = useState<DemoOrg[]>([]);
  const [demoOpen, setDemoOpen] = useState(false);
  const [copiedCode, setCopiedCode] = useState<string | null>(null);
  const [filledAccount, setFilledAccount] = useState<DemoAccount | null>(null);
  const [credentialFlash, setCredentialFlash] = useState(0);
  const [health, setHealth] = useState<{ version?: string; status?: string } | null>(null);
  const tiltRef = useRef<HTMLDivElement>(null);
  const flashTimer = useRef<number | null>(null);
  const fillNoticeTimer = useRef<number | null>(null);

  useEffect(() => {
    if (session) navigate("/", { replace: true });
  }, [session, navigate]);

  useEffect(() => {
    api<{ accounts: DemoAccount[]; organizations: DemoOrg[] }>("/auth/demo-accounts")
      .then((res) => {
        setAccounts(res.accounts);
        setOrgs(res.organizations);
      })
      .catch(() => {
        setAccounts([]);
        setOrgs([]);
      });
  }, []);

  useEffect(() => {
    // A subtle, truthful "system operational" signal built from the public
    // health endpoint. If it is unavailable the pill simply stays hidden.
    let active = true;
    api<{ version?: string; status?: string }>("/health")
      .then((res) => {
        if (active && typeof res?.version === "string") setHealth(res);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, []);

  useEffect(
    () => () => {
      if (flashTimer.current) window.clearTimeout(flashTimer.current);
      if (fillNoticeTimer.current) window.clearTimeout(fillNoticeTimer.current);
    },
    [],
  );

  const grouped = useMemo(() => {
    const map = new Map<string, DemoAccount[]>();
    for (const account of accounts) {
      const key = account.organisation ?? "Demonstration";
      map.set(key, [...(map.get(key) ?? []), account]);
    }
    return [...map.entries()];
  }, [accounts]);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setLoading(true);
    setError(null);
    setFieldErrors({});
    setNotice(null);
    clearFilledAccount();

    if (mode === "register") {
      // Validate locally first so the user never sees an opaque server error
      // for a field we can check in the browser.
      const problems: FieldErrors = {};
      if (name.trim().length < 2) problems.name = "Enter your full name.";
      if (!emailLooksValid(email)) problems.email = "Enter a valid work email address.";
      const unmet = passwordRules(password).filter((rule) => !rule.optional && !rule.ok);
      if (unmet.length > 0) {
        problems.password = `Password needs ${unmet
          .map((rule) => rule.label.toLowerCase())
          .join(", ")}.`;
      }
      if (!orgCode.trim()) problems.organization_code = "Select or enter your organisation.";
      if (!jobTitleId) problems.job_title_id = "Select the job title that best describes your responsibilities.";
      if (customJobTitle.trim() === "" && jobTitleId === "other") {
        problems.custom_job_title = "Describe your job title.";
      }
      if (Object.keys(problems).length > 0) {
        setFieldErrors(problems);
        setError("Please correct the highlighted fields and try again.");
        setLoading(false);
        const first = FIELD_KEYS.find((key) => problems[key]);
        if (first) document.getElementById(first === "organization_code" ? "org" : first === "job_title_id" ? "register-job-title" : first)?.focus();
        return;
      }
    }

    try {
      if (mode === "signin") {
        await login(email.trim(), password);
      } else {
        await register({
          name: name.trim(),
          email: email.trim(),
          password,
          organization_code: orgCode.trim().toUpperCase(),
          job_title_id: jobTitleId,
          custom_job_title: customJobTitle.trim() || null,
        });
        setNotice("Account created as a business user. An administrator can grant a specialist role.");
      }
      navigate("/", { replace: true });
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.fields?.length) {
          const mapped: FieldErrors = {};
          for (const field of err.fields) {
            const key = fieldKeyFromLoc(field.loc);
            if (key && !mapped[key]) mapped[key] = field.msg;
          }
          setFieldErrors(mapped);
        }
        setError(err.message);
      } else {
        setError("Unable to complete the request");
      }
    } finally {
      setLoading(false);
    }
  };

  const clearFieldError = (key: FieldKey) =>
    setFieldErrors((current) => {
      if (!current[key]) return current;
      const next = { ...current };
      delete next[key];
      return next;
    });

  const onTiltMove = (event: React.PointerEvent<HTMLDivElement>) => {
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
    if (window.matchMedia?.("(pointer: coarse)").matches) return;
    const node = tiltRef.current;
    if (!node) return;
    const rect = node.getBoundingClientRect();
    const px = (event.clientX - rect.left) / rect.width - 0.5;
    const py = (event.clientY - rect.top) / rect.height - 0.5;
    node.style.transform = `perspective(1200px) rotateX(${(-py * 5).toFixed(2)}deg) rotateY(${(px * 7).toFixed(2)}deg)`;
  };

  const onTiltLeave = () => {
    if (tiltRef.current) tiltRef.current.style.transform = "perspective(1200px) rotateX(0deg) rotateY(0deg)";
  };

  const capsLockHandler = (event: React.KeyboardEvent<HTMLInputElement>) => {
    setCapsLock(event.getModifierState?.("CapsLock") ?? false);
  };

  /** Generate a policy-compliant password locally; the user can reveal and copy it. */
  const suggestPassword = () => {
    const groups = ["ABCDEFGHJKLMNPQRSTUVWXYZ", "abcdefghijkmnopqrstuvwxyz", "23456789", "!@#$%^&*"];
    const pick = (alphabet: string) => alphabet[Math.floor(Math.random() * alphabet.length)];
    const chars = groups.map(pick);
    const all = groups.join("");
    while (chars.length < 16) chars.push(pick(all));
    for (let i = chars.length - 1; i > 0; i -= 1) {
      const j = Math.floor(Math.random() * (i + 1));
      [chars[i], chars[j]] = [chars[j], chars[i]];
    }
    setPassword(chars.join(""));
    setShowPassword(true);
    clearFieldError("password");
  };

  const copyJoinCode = async (code: string) => {
    if (!navigator.clipboard?.writeText) return;
    try {
      await navigator.clipboard.writeText(code);
      setCopiedCode(code);
      window.setTimeout(() => setCopiedCode((current) => (current === code ? null : current)), 1600);
    } catch {
      setCopiedCode(null);
    }
  };

  const clearFilledAccount = () => {
    setFilledAccount(null);
    if (fillNoticeTimer.current) {
      window.clearTimeout(fillNoticeTimer.current);
      fillNoticeTimer.current = null;
    }
  };

  /**
   * Fill the sign-in form from a demonstration account and make the transfer
   * visible: the card glows, both fields flash, the chooser collapses, focus
   * moves to the email field and a short confirmation appears.
   */
  const applyDemoAccount = (account: DemoAccount) => {
    setMode("signin");
    setEmail(account.email);
    setPassword(account.password);
    setError(null);
    setFieldErrors({});
    setCapsLock(false);
    setNotice(null);
    setDemoOpen(false);
    setFilledAccount(account);
    setCredentialFlash((value) => value + 1);

    if (flashTimer.current) window.clearTimeout(flashTimer.current);
    flashTimer.current = window.setTimeout(() => setCredentialFlash(0), 1500);
    if (fillNoticeTimer.current) window.clearTimeout(fillNoticeTimer.current);
    fillNoticeTimer.current = window.setTimeout(() => setFilledAccount(null), 5200);

    const reduceMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    window.requestAnimationFrame(() => {
      tiltRef.current?.scrollIntoView?.({ behavior: reduceMotion ? "auto" : "smooth", block: "center" });
      document.getElementById("email")?.focus({ preventScroll: true });
    });
  };

  const fieldClass =
    "h-11 rounded-lg border-white/70 bg-white/80 pl-10 text-[13.5px] text-storm shadow-sm backdrop-blur-sm transition-colors placeholder:text-slate-400/90 focus:border-steel/80 focus:bg-white/95";

  return (
    <div
      className="relative flex min-h-screen flex-col items-center justify-center overflow-hidden bg-storm-deep px-4 py-10"
      style={{
        backgroundImage: "url('/assets/login-background.svg')",
        backgroundSize: "cover",
        backgroundPosition: "center",
        backgroundRepeat: "no-repeat",
      }}
    >
      <div
        className="pointer-events-none absolute inset-0 bg-[radial-gradient(120%_110%_at_50%_0%,rgba(30,41,59,0.10)_0%,rgba(22,32,46,0.55)_68%,rgba(22,32,46,0.82)_100%)]"
        aria-hidden
      />

      <LoginScene className="pointer-events-none absolute inset-0 h-full w-full" />

      {health ? (
        <div className="pointer-events-none absolute bottom-4 left-4 z-10 hidden items-center gap-2 rounded-full border border-white/15 bg-white/5 px-3 py-1.5 text-[10.5px] font-medium text-sky-pale/80 backdrop-blur sm:flex">
          <span className="relative flex h-1.5 w-1.5">
            <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400/70" />
            <span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-emerald-400" />
          </span>
          <Activity className="h-3 w-3" aria-hidden />
          {health.status === "ok" ? "Systems operational" : "Service status available"}
          {health.version ? <span className="mono text-sky-pale/50">v{health.version}</span> : null}
        </div>
      ) : null}

      <motion.div
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.4, ease: "easeOut" }}
        className="relative w-full max-w-[420px]"
      >
        <div
          ref={tiltRef}
          onPointerMove={onTiltMove}
          onPointerLeave={onTiltLeave}
          className="transition-transform duration-300 ease-out [transform-style:preserve-3d]"
          style={{ transform: "perspective(1200px)" }}
        >
        <div className={cn("relative overflow-hidden rounded-[26px] border border-white/60 bg-white/[0.6] shadow-[0_40px_110px_-32px_rgba(2,8,20,0.95),inset_0_1px_0_rgba(255,255,255,0.65)] ring-1 ring-inset ring-white/35 backdrop-blur-xl backdrop-saturate-150", credentialFlash > 0 && "animate-credential-glow")}>
          <div
            aria-hidden
            className="pointer-events-none absolute inset-0 bg-[linear-gradient(150deg,rgba(255,255,255,0.32),rgba(255,255,255,0.04)_45%,rgba(220,234,247,0.06))]"
          />
          <div
            aria-hidden
            className="pointer-events-none absolute -left-28 -top-36 h-72 w-80 rotate-[24deg] rounded-full bg-white/25 blur-3xl"
          />
          <div
            aria-hidden
            className="pointer-events-none absolute -bottom-24 -right-20 h-56 w-56 rounded-full bg-steel/20 blur-3xl"
          />
          <div
            aria-hidden
            className="pointer-events-none absolute inset-x-10 top-0 h-px bg-gradient-to-r from-transparent via-white/95 to-transparent"
          />
          <div className="relative px-6 pb-6 pt-8 sm:px-8 sm:pb-7">
            <div className="flex flex-col items-center text-center">
              <img
                src="/assets/brand-mark.svg"
                alt=""
                className="h-12 w-12 rounded-2xl shadow-lg shadow-storm-deep/20 ring-1 ring-storm/10"
              />
              <p className="mt-3 text-[18px] font-semibold leading-none tracking-tight text-storm-deep">ResolveIQ</p>
              <p className="mt-2 text-[9.5px] font-semibold uppercase tracking-[0.18em] text-storm/80">
                Agentic incident intelligence
              </p>
            </div>

            <div className="mt-7 text-center">
              <h1 className="text-[26px] font-semibold tracking-tight text-storm-deep">
                {mode === "signin" ? "Welcome back" : "Create your account"}
              </h1>
              <p className="mt-1.5 text-[13px] leading-relaxed text-storm">
                {mode === "signin"
                  ? "Sign in to your secure enterprise workspace."
                  : "Register a business workspace account in a few steps."}
              </p>
            </div>

            <div
              className="mt-6 grid grid-cols-2 gap-1 rounded-xl border border-white/50 bg-white/30 p-1 backdrop-blur-sm"
              role="tablist"
              aria-label="Authentication mode"
            >
              {(
                [
                  ["signin", "Sign in", <KeyRound className="h-3.5 w-3.5" />],
                  ["register", "Register", <UserPlus className="h-3.5 w-3.5" />],
                ] as const
              ).map(([key, label, icon]) => (
                <button
                  key={key}
                  type="button"
                  role="tab"
                  aria-selected={mode === key}
                  onClick={() => {
                    setMode(key);
                    setError(null);
                    setFieldErrors({});
                    setNotice(null);
                    setCapsLock(false);
                    clearFilledAccount();
                    setEmail("");
                    setPassword("");
                    setJobTitleId(null);
                    setCustomJobTitle("");
                  }}
                  className={cn(
                    "inline-flex items-center justify-center gap-1.5 rounded-lg px-3 py-2 text-[12.5px] font-medium transition-all",
                    mode === key
                      ? "bg-white/95 text-storm-deep shadow-card ring-1 ring-white/70"
                      : "text-storm/85 hover:bg-white/55 hover:text-storm",
                  )}
                >
                  {icon}
                  {label}
                </button>
              ))}
            </div>

            <form onSubmit={submit} className="mt-5 space-y-3.5">
              {mode === "register" ? (
                <div>
                  <Label htmlFor="name">Full name</Label>
                  <Input
                    id="name"
                    value={name}
                    onChange={(e) => {
                      setName(e.target.value);
                      clearFieldError("name");
                    }}
                    autoComplete="name"
                    placeholder="Jordan Lee"
                    className={cn(
                      "h-11 rounded-lg border-white/70 bg-white/80 text-[13.5px] shadow-sm backdrop-blur-sm focus:bg-white/95",
                      fieldErrors.name && "border-critical/70 bg-red-50/40 focus:ring-critical/20",
                    )}
                    aria-invalid={Boolean(fieldErrors.name)}
                    aria-describedby={fieldErrors.name ? "name-error" : undefined}
                    required
                  />
                  {fieldErrors.name ? (
                    <p id="name-error" className="mt-1 flex items-center gap-1 text-[11px] text-critical">
                      <AlertTriangle className="h-3 w-3 shrink-0" /> {fieldErrors.name}
                    </p>
                  ) : null}
                </div>
              ) : null}

              <div>
                <Label htmlFor="email">Work email</Label>
                <div className="relative">
                  <Mail className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                  <Input
                    id="email"
                    type="email"
                    autoComplete="username"
                    value={email}
                    onChange={(e) => {
                      setEmail(e.target.value);
                      clearFieldError("email");
                      clearFilledAccount();
                    }}
                    placeholder="you@company.com"
                    className={cn(
                      fieldClass,
                      credentialFlash > 0 && "animate-field-fill",
                      fieldErrors.email && "border-critical/70 bg-red-50/40 focus:ring-critical/20",
                    )}
                    aria-invalid={Boolean(fieldErrors.email)}
                    aria-describedby={fieldErrors.email ? "email-error" : undefined}
                    required
                  />
                </div>
                {fieldErrors.email ? (
                  <p id="email-error" className="mt-1 flex items-center gap-1 text-[11px] text-critical">
                    <AlertTriangle className="h-3 w-3 shrink-0" /> {fieldErrors.email}
                  </p>
                ) : null}
              </div>

              <div>
                <Label
                  htmlFor="password"
                  hint={mode === "register" ? "10+ chars, upper, lower, digit" : undefined}
                >
                  Password
                </Label>
                <div className="relative">
                  <LockKeyhole className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                  <Input
                    id="password"
                    type={showPassword ? "text" : "password"}
                    autoComplete={mode === "signin" ? "current-password" : "new-password"}
                    value={password}
                    onChange={(e) => {
                      setPassword(e.target.value);
                      clearFieldError("password");
                      clearFilledAccount();
                    }}
                    onKeyDown={capsLockHandler}
                    onKeyUp={capsLockHandler}
                    onBlur={() => setCapsLock(false)}
                    placeholder="Enter your password"
                    className={cn(
                      fieldClass,
                      "pr-11",
                      credentialFlash > 0 && "animate-field-fill",
                      fieldErrors.password && "border-critical/70 bg-red-50/40 focus:ring-critical/20",
                    )}
                    aria-invalid={Boolean(fieldErrors.password)}
                    aria-describedby={fieldErrors.password ? "password-error" : mode === "register" ? "password-policy" : undefined}
                    required
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((value) => !value)}
                    className="absolute right-2 top-1/2 -translate-y-1/2 rounded-md p-1.5 text-slate-400 transition-colors hover:bg-ice hover:text-storm"
                    aria-label={showPassword ? "Hide password" : "Show password"}
                    aria-pressed={showPassword}
                    tabIndex={-1}
                  >
                    {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                  </button>
                </div>
                {capsLock ? (
                  <p className="mt-1 flex items-center gap-1 text-[11px] font-medium text-warning" role="status">
                    <AlertTriangle className="h-3 w-3 shrink-0" /> Caps Lock is on
                  </p>
                ) : null}
                {fieldErrors.password ? (
                  <p id="password-error" className="mt-1 flex items-center gap-1 text-[11px] text-critical">
                    <AlertTriangle className="h-3 w-3 shrink-0" /> {fieldErrors.password}
                  </p>
                ) : null}
                {mode === "register" ? (
                  <div className="mt-1 flex items-center justify-between gap-2">
                    <span className="text-[10.5px] text-storm/70">Use a unique passphrase.</span>
                    <button
                      type="button"
                      onClick={suggestPassword}
                      className="text-[11px] font-medium text-steel-dark underline-offset-2 hover:underline"
                    >
                      Suggest strong password
                    </button>
                  </div>
                ) : null}
                {mode === "register" ? (
                  <div id="password-policy">
                    <PasswordMeter password={password} />
                  </div>
                ) : null}
              </div>

              {mode === "register" ? (
                <>
                  <div>
                    <Label htmlFor="org" hint="Required">
                      Organisation
                    </Label>
                    {orgs.length > 0 ? (
                      <Select
                        id="org"
                        value={orgCode}
                        onChange={(e) => {
                          setOrgCode(e.target.value);
                          clearFieldError("organization_code");
                        }}
                        className={cn(
                          "h-11 rounded-lg border-white/70 bg-white/80 text-[13.5px] shadow-sm backdrop-blur-sm focus:bg-white/95",
                          fieldErrors.organization_code && "border-critical/70 bg-red-50/40",
                        )}
                        aria-invalid={Boolean(fieldErrors.organization_code)}
                        required
                      >
                        {orgs.map((org) => (
                          <option key={org.id} value={org.registration_code}>
                            {org.name}
                          </option>
                        ))}
                      </Select>
                    ) : (
                      <Input
                        id="org"
                        value={orgCode}
                        onChange={(e) => {
                          setOrgCode(e.target.value);
                          clearFieldError("organization_code");
                        }}
                        placeholder="Organisation join code"
                        className={cn(
                          "h-11 rounded-lg border-white/70 bg-white/80 text-[13.5px] shadow-sm backdrop-blur-sm focus:bg-white/95",
                          fieldErrors.organization_code && "border-critical/70 bg-red-50/40",
                        )}
                        aria-invalid={Boolean(fieldErrors.organization_code)}
                        required
                      />
                    )}
                    {fieldErrors.organization_code ? (
                      <p className="mt-1 flex items-center gap-1 text-[11px] text-critical">
                        <AlertTriangle className="h-3 w-3 shrink-0" /> {fieldErrors.organization_code}
                      </p>
                    ) : null}
                  </div>
                  <div>
                    <JobTitleCombobox
                      id="register-job-title"
                      value={jobTitleId}
                      onChange={(id) => {
                        setJobTitleId(id);
                        clearFieldError("job_title_id");
                      }}
                      customTitle={customJobTitle}
                      onCustomTitleChange={(value) => {
                        setCustomJobTitle(value);
                        clearFieldError("custom_job_title");
                      }}
                      hint="Required"
                    />
                    {fieldErrors.job_title_id ? (
                      <p className="mt-1 flex items-center gap-1 text-[11px] text-critical">
                        <AlertTriangle className="h-3 w-3 shrink-0" /> {fieldErrors.job_title_id}
                      </p>
                    ) : null}
                    {fieldErrors.custom_job_title ? (
                      <p className="mt-1 flex items-center gap-1 text-[11px] text-critical">
                        <AlertTriangle className="h-3 w-3 shrink-0" /> {fieldErrors.custom_job_title}
                      </p>
                    ) : null}
                  </div>
                  <p className="rounded-lg border border-border bg-ice/80 px-3 py-2 text-[11px] leading-relaxed text-slate-600">
                    <ShieldCheck className="mr-1 inline h-3 w-3 text-steel-dark" />
                    Self-registration always creates a <strong>business user</strong> in the selected
                    organisation. Administrator, responder, approver and vendor roles are assigned only by an
                    authorised administrator.
                  </p>
                </>
              ) : null}

              {error ? (
                <ErrorNotice
                  title={Object.keys(fieldErrors).length > 0 ? "Please check your details" : "Request failed"}
                  message={error}
                />
              ) : null}
              {notice ? (
                <div className="flex items-start gap-2 rounded-xl border border-green-200 bg-green-50 px-3 py-2 text-[12px] text-green-800">
                  <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  <span>{notice}</span>
                </div>
              ) : null}

              <Button
                type="submit"
                variant="primary"
                className="mt-1 h-11 w-full rounded-lg bg-storm-deep text-[14px] shadow-lg shadow-storm-deep/25 hover:bg-storm-darker"
                loading={loading}
                size="lg"
              >
                {mode === "signin" ? "Sign in" : "Create business account"}
                <ArrowRight className="h-4 w-4" />
              </Button>
            </form>

            <div className="mt-6 flex items-center justify-center gap-2 border-t border-white/45 pt-4 text-[11px] font-medium text-storm/80">
              <ShieldCheck className="h-3.5 w-3.5 text-steel-dark" />
              Secure enterprise workspace
            </div>
          </div>
        </div>

        {accounts.length > 0 ? (
          <div className="mt-4 overflow-hidden rounded-2xl border border-white/45 bg-white/[0.66] shadow-[0_24px_70px_-28px_rgba(2,8,20,0.85)] ring-1 ring-inset ring-white/30 backdrop-blur-xl backdrop-saturate-150">
            <button
              type="button"
              onClick={() => setDemoOpen((v) => !v)}
              className="flex w-full items-center justify-between gap-2 px-4 py-3 text-left"
              aria-expanded={demoOpen}
            >
              <span className="flex items-center gap-2 text-[12px] font-medium text-storm-deep">
                <Sparkles className="h-3.5 w-3.5 text-steel-dark" />
                Explore demonstration accounts
                <Badge tone="warning">demo</Badge>
              </span>
              <ChevronDown
                className={cn("h-4 w-4 text-slate-400 transition-transform", demoOpen && "rotate-180")}
              />
            </button>
            {demoOpen ? (
              <div className="animate-slide-up space-y-3 border-t border-white/50 px-4 py-3">
                <p className="text-[11px] leading-relaxed text-storm/85">
                  Fictional tenants and users for review. Credentials are never reused in production. Use the
                  organisation codes shown to try self-registration.
                </p>
                {grouped.map(([orgName, rows]) => (
                  <div key={orgName}>
                    <p className="mb-1.5 flex items-center gap-1 text-[10.5px] font-semibold uppercase tracking-wide text-storm/80">
                      <Building2 className="h-3 w-3" /> {orgName}
                    </p>
                    <div className="space-y-1">
                      {rows.map((account) => (
                        <button
                          key={account.email}
                          type="button"
                          onClick={() => applyDemoAccount(account)}
                          className={cn(
                            "flex w-full items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 text-left transition-all hover:border-steel/40 hover:bg-white/90 active:scale-[0.99]",
                            filledAccount?.email === account.email
                              ? "border-steel/50 bg-sky-pale/70"
                              : "border-transparent bg-white/60",
                          )}
                        >
                          <span className="min-w-0">
                            <span className="block truncate text-[11.5px] font-medium text-storm">
                              {account.name}
                            </span>
                            <span className="block truncate text-[10px] text-storm/80">{account.title}</span>
                          </span>
                          <span className="flex shrink-0 items-center gap-1 rounded bg-sky-pale px-1.5 py-0.5 text-[9.5px] font-semibold uppercase text-storm">
                            {ROLE_LABEL[account.role] ?? account.role}
                            <ArrowRight className="h-2.5 w-2.5" />
                          </span>
                        </button>
                      ))}
                    </div>
                  </div>
                ))}
                {orgs.length > 0 ? (
                  <div className="rounded-lg bg-white/45 px-2.5 py-2 ring-1 ring-white/45">
                    <p className="text-[10.5px] font-medium text-storm/80">Join codes · click to copy</p>
                    <div className="mt-1 flex flex-wrap gap-1.5">
                      {orgs.map((org) => (
                        <button
                          key={org.id}
                          type="button"
                          onClick={() => copyJoinCode(org.registration_code)}
                          title="Copy join code"
                          className="mono inline-flex items-center gap-1 rounded bg-white/90 px-1.5 py-0.5 text-[10px] text-storm ring-1 ring-white/70 transition-colors hover:bg-white hover:ring-steel/40"
                        >
                          {org.registration_code}
                          {copiedCode === org.registration_code ? (
                            <CheckCircle2 className="h-2.5 w-2.5 text-success" aria-hidden />
                          ) : null}
                        </button>
                      ))}
                    </div>
                    <span className="sr-only" aria-live="polite">
                      {copiedCode ? `Copied ${copiedCode}` : ""}
                    </span>
                  </div>
                ) : null}
              </div>
            ) : null}
          </div>
        ) : null}
        </div>
      </motion.div>

      <AnimatePresence>
        {filledAccount ? (
          <motion.div
            key={filledAccount.email}
            role="status"
            aria-live="polite"
            initial={prefersReduced ? { opacity: 0 } : { opacity: 0, y: 16, scale: 0.97 }}
            animate={prefersReduced ? { opacity: 1 } : { opacity: 1, y: 0, scale: 1 }}
            exit={prefersReduced ? { opacity: 0 } : { opacity: 0, y: 12, scale: 0.97 }}
            transition={{ duration: 0.26, ease: "easeOut" }}
            className="fixed inset-x-4 bottom-6 z-30 mx-auto flex max-w-[380px] items-center gap-2.5 rounded-xl border border-white/15 bg-storm-deep/90 px-3.5 py-2.5 text-[12px] text-sky-pale shadow-lift backdrop-blur-xl"
          >
            <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-emerald-400/15 text-emerald-300 ring-1 ring-emerald-400/40">
              <CheckCircle2 className="h-3.5 w-3.5" aria-hidden />
            </span>
            <span className="min-w-0">
              <span className="block truncate font-medium">
                {filledAccount.name}&rsquo;s credentials are filled in
              </span>
              <span className="block text-[10.5px] text-sky-pale/70">Review the email and press Sign in.</span>
            </span>
          </motion.div>
        ) : null}
      </AnimatePresence>
    </div>
  );
}
