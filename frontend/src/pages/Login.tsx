import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { motion } from "framer-motion";
import {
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
  const [notice, setNotice] = useState<string | null>(null);
  const [accounts, setAccounts] = useState<DemoAccount[]>([]);
  const [orgs, setOrgs] = useState<DemoOrg[]>([]);
  const [demoOpen, setDemoOpen] = useState(false);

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
    setNotice(null);
    try {
      if (mode === "signin") {
        await login(email.trim(), password);
      } else {
        if (!jobTitleId) {
          setError("Select the job title that best describes your responsibilities.");
          setLoading(false);
          return;
        }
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
      setError(err instanceof ApiError ? err.message : "Unable to complete the request");
    } finally {
      setLoading(false);
    }
  };

  const fieldClass = "h-11 rounded-lg border-border/90 bg-white pl-10 text-[13.5px] shadow-sm";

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

      <motion.div
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.4, ease: "easeOut" }}
        className="relative w-full max-w-[420px]"
      >
        <div className="overflow-hidden rounded-[26px] border border-white/25 bg-cloud shadow-[0_32px_90px_-28px_rgba(0,0,0,0.72)]">
          <div className="px-6 pb-6 pt-8 sm:px-8 sm:pb-7">
            <div className="flex flex-col items-center text-center">
              <img
                src="/assets/brand-mark.svg"
                alt=""
                className="h-12 w-12 rounded-2xl shadow-lg shadow-storm-deep/20 ring-1 ring-storm/10"
              />
              <p className="mt-3 text-[18px] font-semibold leading-none tracking-tight text-storm-deep">ResolveIQ</p>
              <p className="mt-2 text-[9.5px] font-semibold uppercase tracking-[0.18em] text-slate-500">
                Agentic incident intelligence
              </p>
            </div>

            <div className="mt-7 text-center">
              <h1 className="text-[26px] font-semibold tracking-tight text-storm-deep">
                {mode === "signin" ? "Welcome back" : "Create your account"}
              </h1>
              <p className="mt-1.5 text-[13px] leading-relaxed text-slate-500">
                {mode === "signin"
                  ? "Sign in to your secure enterprise workspace."
                  : "Register a business workspace account in a few steps."}
              </p>
            </div>

            <div
              className="mt-6 grid grid-cols-2 gap-1 rounded-xl border border-border/80 bg-ice/85 p-1"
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
                    setNotice(null);
                    setEmail("");
                    setPassword("");
                    setJobTitleId(null);
                    setCustomJobTitle("");
                  }}
                  className={cn(
                    "inline-flex items-center justify-center gap-1.5 rounded-lg px-3 py-2 text-[12.5px] font-medium transition-colors",
                    mode === key
                      ? "bg-white text-storm-deep shadow-card ring-1 ring-border/70"
                      : "text-slate-500 hover:bg-white/60 hover:text-storm",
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
                    onChange={(e) => setName(e.target.value)}
                    autoComplete="name"
                    placeholder="Jordan Lee"
                    className="h-11 rounded-lg text-[13.5px]"
                    required
                  />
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
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="you@company.com"
                    className={fieldClass}
                    required
                  />
                </div>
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
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Enter your password"
                    className={cn(fieldClass, "pr-11")}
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
                        onChange={(e) => setOrgCode(e.target.value)}
                        className="h-11 rounded-lg text-[13.5px]"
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
                        onChange={(e) => setOrgCode(e.target.value)}
                        placeholder="Organisation join code"
                        className="h-11 rounded-lg text-[13.5px]"
                        required
                      />
                    )}
                  </div>
                  <JobTitleCombobox
                    id="register-job-title"
                    value={jobTitleId}
                    onChange={setJobTitleId}
                    customTitle={customJobTitle}
                    onCustomTitleChange={setCustomJobTitle}
                    hint="Required"
                  />
                  <p className="rounded-lg border border-border bg-ice/80 px-3 py-2 text-[11px] leading-relaxed text-slate-600">
                    <ShieldCheck className="mr-1 inline h-3 w-3 text-steel-dark" />
                    Self-registration always creates a <strong>business user</strong> in the selected
                    organisation. Administrator, responder, approver and vendor roles are assigned only by an
                    authorised administrator.
                  </p>
                </>
              ) : null}

              {error ? <ErrorNotice title="Request failed" message={error} /> : null}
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

            <div className="mt-6 flex items-center justify-center gap-2 border-t border-border/80 pt-4 text-[11px] font-medium text-slate-500">
              <ShieldCheck className="h-3.5 w-3.5 text-steel-dark" />
              Secure enterprise workspace
            </div>
          </div>
        </div>

        {accounts.length > 0 ? (
          <div className="mt-4 overflow-hidden rounded-2xl border border-white/20 bg-white/95 shadow-[0_20px_60px_-24px_rgba(0,0,0,0.55)] backdrop-blur">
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
              <div className="space-y-3 border-t border-border/70 px-4 py-3">
                <p className="text-[11px] leading-relaxed text-slate-500">
                  Fictional tenants and users for review. Credentials are never reused in production. Use the
                  organisation codes shown to try self-registration.
                </p>
                {grouped.map(([orgName, rows]) => (
                  <div key={orgName}>
                    <p className="mb-1.5 flex items-center gap-1 text-[10.5px] font-semibold uppercase tracking-wide text-slate-500">
                      <Building2 className="h-3 w-3" /> {orgName}
                    </p>
                    <div className="space-y-1">
                      {rows.map((account) => (
                        <button
                          key={account.email}
                          type="button"
                          onClick={() => {
                            setMode("signin");
                            setEmail(account.email);
                            setPassword(account.password);
                            setError(null);
                          }}
                          className="flex w-full items-center justify-between gap-2 rounded-lg border border-transparent bg-white px-2.5 py-1.5 text-left transition-colors hover:border-steel/40 hover:bg-ice/60"
                        >
                          <span className="min-w-0">
                            <span className="block truncate text-[11.5px] font-medium text-storm">
                              {account.name}
                            </span>
                            <span className="block truncate text-[10px] text-slate-500">{account.title}</span>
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
                  <div className="rounded-lg bg-ice px-2.5 py-2">
                    <p className="text-[10.5px] font-medium text-slate-600">Join codes</p>
                    <div className="mt-1 flex flex-wrap gap-1.5">
                      {orgs.map((org) => (
                        <span key={org.id} className="mono rounded bg-white px-1.5 py-0.5 text-[10px] text-storm">
                          {org.registration_code}
                        </span>
                      ))}
                    </div>
                  </div>
                ) : null}
              </div>
            ) : null}
          </div>
        ) : null}
      </motion.div>
    </div>
  );
}
