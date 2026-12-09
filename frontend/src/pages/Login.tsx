import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { motion } from "framer-motion";
import { Activity, ArrowRight, CheckCircle2, KeyRound, ShieldCheck, Sparkles, Workflow } from "lucide-react";
import { useAuth } from "../lib/auth";
import { ApiError, api } from "../lib/api";
import { Button, ErrorNotice, Input, Label } from "../components/ui/primitives";

interface DemoAccount {
  email: string;
  name: string;
  role: string;
  title: string;
  password: string;
}

export function LoginPage() {
  const { login, session } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("responder@resolveiq.demo");
  const [password, setPassword] = useState("ResolveIQ!2026");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [accounts, setAccounts] = useState<DemoAccount[]>([]);

  useEffect(() => {
    if (session) navigate("/", { replace: true });
  }, [session, navigate]);

  useEffect(() => {
    api<{ accounts: DemoAccount[] }>("/auth/demo-accounts")
      .then((res) => setAccounts(res.accounts))
      .catch(() => setAccounts([]));
  }, []);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setLoading(true);
    setError(null);
    try {
      await login(email.trim(), password);
      navigate("/", { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to sign in");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="grid min-h-screen lg:grid-cols-[1.05fr_1fr]">
      {/* Brand panel */}
      <div className="relative hidden flex-col justify-between overflow-hidden bg-storm-deep p-10 text-white lg:flex">
        <div
          className="pointer-events-none absolute inset-0 opacity-[0.12]"
          style={{
            backgroundImage:
              "radial-gradient(circle at 20% 10%, #7EA5C7 0, transparent 38%), radial-gradient(circle at 85% 80%, #DCEAF7 0, transparent 42%)",
          }}
        />
        <div className="relative">
          <div className="flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-steel/20 text-steel">
              <Activity className="h-5 w-5" />
            </span>
            <div>
              <p className="text-base font-semibold leading-none">ResolveIQ</p>
              <p className="mt-1 text-[10px] uppercase tracking-[0.16em] text-slate-400">Enterprise incident intelligence</p>
            </div>
          </div>

          <motion.div
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: 0.1, duration: 0.4 }}
            className="mt-16 max-w-lg"
          >
            <p className="mb-3 inline-flex items-center gap-1.5 rounded-full border border-white/15 bg-white/5 px-3 py-1 text-[11px] font-medium text-steel">
              <Sparkles className="h-3 w-3" /> Agentic AI · verified, not guessed
            </p>
            <h1 className="text-[34px] font-semibold leading-[1.15] tracking-tight text-balance">
              From business disruption to intelligent resolution.
            </h1>
            <p className="mt-4 text-[14px] leading-relaxed text-slate-300">
              ResolveIQ interprets a business request, plans and executes a multi-step investigation, retrieves
              enterprise runbooks, invokes real diagnostic APIs, verifies every factual claim, and pauses for human
              approval before anything changes.
            </p>
          </motion.div>

          <div className="mt-10 grid max-w-lg gap-3">
            {[
              { icon: <Workflow className="h-4 w-4" />, title: "Stateful LangGraph workflow", body: "Conditional branching, bounded replanning and resumable checkpoints." },
              { icon: <ShieldCheck className="h-4 w-4" />, title: "Human approval enforced server-side", body: "Risk-classified actions cannot execute without an authorised decision." },
              { icon: <CheckCircle2 className="h-4 w-4" />, title: "Claim-level verification", body: "Unsupported or contradicted claims are removed, never smoothed over." },
            ].map((item) => (
              <div key={item.title} className="flex gap-3 rounded-xl border border-white/10 bg-white/[0.04] p-3.5">
                <span className="mt-0.5 text-steel">{item.icon}</span>
                <div>
                  <p className="text-[12.5px] font-medium text-white">{item.title}</p>
                  <p className="mt-0.5 text-[11.5px] leading-relaxed text-slate-400">{item.body}</p>
                </div>
              </div>
            ))}
          </div>
        </div>
        <p className="relative text-[10.5px] leading-relaxed text-slate-500">
          Enterprise knowledge and GitHub seed data in this deployment are fictional demonstration data and are labelled
          as such throughout the product.
        </p>
      </div>

      {/* Form panel */}
      <div className="flex items-center justify-center px-5 py-10 sm:px-8">
        <div className="w-full max-w-[420px]">
          <div className="mb-6 flex items-center gap-2 lg:hidden">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-storm text-white">
              <Activity className="h-4 w-4" />
            </span>
            <p className="text-[15px] font-semibold text-storm-deep">ResolveIQ</p>
          </div>

          <h2 className="text-[22px] font-semibold tracking-tight text-storm-deep">Sign in to the command center</h2>
          <p className="mt-1 text-[13px] text-slate-500">
            Role-based access control is enforced on the server for every request.
          </p>

          <form onSubmit={submit} className="mt-6 space-y-4">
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
              <Label htmlFor="password">Password</Label>
              <Input
                id="password"
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
            </div>
            {error ? <ErrorNotice title="Sign-in failed" message={error} /> : null}
            <Button type="submit" className="w-full" loading={loading} size="lg">
              <KeyRound className="h-4 w-4" />
              Sign in
            </Button>
          </form>

          {accounts.length > 0 ? (
            <div className="mt-7 rounded-xl border border-border bg-ice p-4">
              <p className="text-[11px] font-semibold uppercase tracking-[0.08em] text-slate-500">
                Demonstration accounts
              </p>
              <p className="mt-1 text-[11.5px] leading-relaxed text-slate-500">
                Different roles demonstrate approval authority and RBAC enforcement.
              </p>
              <div className="mt-3 space-y-1.5">
                {accounts.map((account) => (
                  <button
                    key={account.email}
                    type="button"
                    onClick={() => {
                      setEmail(account.email);
                      setPassword(account.password);
                    }}
                    className="flex w-full items-center justify-between gap-2 rounded-lg border border-transparent bg-white px-2.5 py-2 text-left transition-colors hover:border-steel/40"
                  >
                    <span className="min-w-0">
                      <span className="block truncate text-[12px] font-medium text-storm">{account.name}</span>
                      <span className="block truncate text-[10.5px] text-slate-500">{account.title}</span>
                    </span>
                    <span className="flex shrink-0 items-center gap-1 rounded bg-sky-pale px-1.5 py-0.5 text-[10px] font-semibold uppercase text-storm">
                      {account.role}
                      <ArrowRight className="h-2.5 w-2.5" />
                    </span>
                  </button>
                ))}
              </div>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}
