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

  return (
    <div
      className="relative flex min-h-screen flex-col items-center justify-center px-4 py-10"
      style={{
        backgroundImage: "url('/assets/login-background.svg')",
        backgroundSize: "cover",
        backgroundPosition: "center",
        backgroundRepeat: "no-repeat",
      }}
    >
      <div className="absolute inset-0 bg-white/55 backdrop-blur-[1px]" aria-hidden />

      <motion.div
        initial={{ opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.35 }}
        className="relative w-full max-w-[440px]"
      >
        <div className="mb-5 flex flex-col items-center text-center">
          <img src="/assets/brand-mark.svg" alt="" className="h-11 w-11 rounded-2xl shadow-card" />
          <h1 className="mt-3 text-[22px] font-semibold tracking-tight text-storm-deep">ResolveIQ</h1>
          <p className="mt-1 text-[12.5px] text-slate-500">Secure multi-tenant incident intelligence</p>
        </div>

        <div className="rounded-2xl border border-white/70 bg-white/92 p-6 shadow-lift backdrop-blur-sm">
          <div className="mb-5 grid grid-cols-2 gap-1 rounded-lg bg-ice p-1" role="tablist" aria-label="Authentication mode">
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
                  "inline-flex items-center justify-center gap-1.5 rounded-md px-3 py-1.5 text-[12.5px] font-medium transition-colors",
                  mode === key ? "bg-white text-storm shadow-card" : "text-slate-500 hover:text-storm",
                )}
              >
                {icon}
                {label}
              </button>
            ))}
          </div>

          <form onSubmit={submit} className="space-y-3.5">
            {mode === "register" ? (
              <div>
                <Label htmlFor="name">Full name</Label>
                <Input
                  id="name"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  autoComplete="name"
                  placeholder="Jordan Lee"
                  required
                />
              </div>
            ) : null}

            <div>
              <Label htmlFor="email">Work email</Label>
              <Input
                id="email"
                type="email"
                autoComplete="username"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@company.com"
                required
              />
            </div>

            <div>
              <Label htmlFor="password" hint={mode === "register" ? "10+ chars, upper, lower, digit" : undefined}>
                Password
              </Label>
              <div className="relative">
                <Input
                  id="password"
                  type={showPassword ? "text" : "password"}
                  autoComplete={mode === "signin" ? "current-password" : "new-password"}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••••"
                  className="pr-10"
                  required
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((value) => !value)}
                  className="absolute right-1.5 top-1/2 -translate-y-1/2 rounded-md p-1.5 text-slate-400 transition-colors hover:bg-ice hover:text-storm"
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
                    <Select id="org" value={orgCode} onChange={(e) => setOrgCode(e.target.value)} required>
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
                <p className="rounded-lg border border-border bg-ice px-3 py-2 text-[11px] leading-relaxed text-slate-600">
                  <ShieldCheck className="mr-1 inline h-3 w-3 text-steel-dark" />
                  Self-registration always creates a <strong>business user</strong> in the selected organisation.
                  Administrator, responder, approver and vendor roles are assigned only by an authorised administrator.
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

            <Button type="submit" className="w-full" loading={loading} size="lg">
              {mode === "signin" ? <KeyRound className="h-4 w-4" /> : <UserPlus className="h-4 w-4" />}
              {mode === "signin" ? "Sign in" : "Create business account"}
            </Button>
          </form>

          <p className="mt-4 flex items-center justify-center gap-1.5 text-[10.5px] text-slate-400">
            <ShieldCheck className="h-3 w-3" /> Authentication, role and tenant checks are enforced by the API.
          </p>
        </div>

        {accounts.length > 0 ? (
          <div className="mt-3 rounded-xl border border-white/70 bg-white/85 shadow-card backdrop-blur-sm">
            <button
              type="button"
              onClick={() => setDemoOpen((v) => !v)}
              className="flex w-full items-center justify-between gap-2 px-4 py-3 text-left"
              aria-expanded={demoOpen}
            >
              <span className="flex items-center gap-2 text-[12px] font-medium text-storm">
                <Sparkles className="h-3.5 w-3.5 text-steel-dark" />
                Demonstration accounts
                <Badge tone="warning">demo</Badge>
              </span>
              <ChevronDown className={cn("h-4 w-4 text-slate-400 transition-transform", demoOpen && "rotate-180")} />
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
                          className="flex w-full items-center justify-between gap-2 rounded-lg border border-transparent bg-white px-2.5 py-1.5 text-left transition-colors hover:border-steel/40"
                        >
                          <span className="min-w-0">
                            <span className="block truncate text-[11.5px] font-medium text-storm">{account.name}</span>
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
