import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { motion } from "framer-motion";
import {
  ArrowRight,
  BrainCircuit,
  FileSearch,
  Info,
  Layers,
  Lightbulb,
  Send,
  ShieldCheck,
  Sparkles,
  Workflow,
} from "lucide-react";
import { PageHeader } from "../components/layout/AppShell";
import { Badge, Button, Card, CardBody, CardHeader, ErrorNotice, Input, Label, Textarea } from "../components/ui/primitives";
import { api, ApiError } from "../lib/api";
import { useAuth } from "../lib/auth";
import { roleLabel } from "../components/domain";
import type { AssistantOverview, Investigation } from "../lib/types";

const FALLBACK_EXAMPLES = [
  {
    title: "Payment failure",
    body: "Customers are experiencing payment failures, and orders are getting cancelled. Investigate the issue and recommend a resolution.",
    services: "payment-service, checkout-api",
    context: "Failures started this morning around 09:00 UTC after a deployment.",
  },
  {
    title: "Login outage",
    body: "Employees are unable to log in to the internal application. Identify the issue and recommend a solution.",
    services: "identity-service",
    context: "The failures affect every employee, not one team.",
  },
  {
    title: "Ambiguous request",
    body: "The application is not working properly. Fix it.",
    services: "",
    context: "",
  },
];

export function NewInvestigationPage() {
  const navigate = useNavigate();
  const { user } = useAuth();
  const [request, setRequest] = useState("");
  const [context, setContext] = useState("");
  const [services, setServices] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<{ loc: string; msg: string }[]>([]);
  const [examples, setExamples] = useState(FALLBACK_EXAMPLES);

  useEffect(() => {
    let cancelled = false;
    api<AssistantOverview>("/assistant")
      .then((overview) => {
        if (cancelled || overview.examples.length === 0) return;
        setExamples(
          overview.examples.map((example) => ({
            title: example.title,
            body: example.request,
            services: example.services.join(", "),
            context: example.context ?? "",
          })),
        );
      })
      .catch(() => {
        /* keep the local examples when the assistant endpoint is unavailable */
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    setFieldErrors([]);
    if (request.trim().length < 12) {
      setError("Describe the business problem in at least a sentence — the agents need something to interpret.");
      return;
    }
    setSubmitting(true);
    try {
      const created = await api<Investigation>("/investigations", {
        method: "POST",
        body: {
          request: request.trim(),
          business_context: context.trim() || null,
          affected_services: services
            .split(",")
            .map((s) => s.trim())
            .filter(Boolean),
        },
      });
      navigate(`/investigations/${created.id}`);
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
        setFieldErrors(err.fields ?? []);
      } else {
        setError("Unable to start the investigation.");
      }
      setSubmitting(false);
    }
  };

  return (
    <div className="mx-auto max-w-[1180px]">
      <PageHeader
        eyebrow="New investigation"
        title="Describe the problem in business language"
        description="ResolveIQ interprets the request, builds a dynamic plan, retrieves internal runbooks, calls real diagnostic services and verifies every claim before recommending action."
      />

      {error ? <ErrorNotice title="Could not create investigation" message={error} className="mb-4" /> : null}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1.45fr_1fr]">
        <Card>
          <CardHeader
            title="Business request"
            subtitle="Natural language. No runbook syntax or query language required."
            icon={<FileSearch className="h-4 w-4" />}
          />
          <CardBody>
            <form onSubmit={submit} className="space-y-4">
              <div>
                <Label htmlFor="request" hint={`${request.trim().length}/4000`}>
                  What is happening?
                </Label>
                <Textarea
                  id="request"
                  value={request}
                  onChange={(e) => setRequest(e.target.value)}
                  maxLength={4000}
                  placeholder="e.g. Customers are experiencing payment failures, and orders are getting cancelled. Investigate the issue and recommend a resolution."
                  className="min-h-[132px]"
                  required
                />
                {fieldErrors
                  .filter((f) => f.loc.includes("request"))
                  .map((f) => (
                    <p key={f.loc} className="mt-1 text-[11.5px] text-critical">
                      {f.msg}
                    </p>
                  ))}
              </div>

              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <Label htmlFor="services" hint="optional">
                    Affected services
                  </Label>
                  <Input
                    id="services"
                    value={services}
                    onChange={(e) => setServices(e.target.value)}
                    placeholder="payment-service, checkout-api"
                  />
                  <p className="mt-1 text-[11px] text-slate-400">Comma separated. Helps scope the investigation.</p>
                </div>
                <div>
                  <Label htmlFor="context" hint="optional">
                    Business context
                  </Label>
                  <Input
                    id="context"
                    value={context}
                    onChange={(e) => setContext(e.target.value)}
                    placeholder="Failures started around 09:00 UTC"
                  />
                  <p className="mt-1 text-[11px] text-slate-400">Timing, scope, blast radius or recent changes.</p>
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-ice px-3 py-2.5">
                <p className="flex items-start gap-2 text-[11.5px] leading-relaxed text-slate-600">
                  <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-steel-dark" />
                  Any action with side effects is paused for an authorised administrator or approver in your organisation. Nothing is executed automatically.
                </p>
                <Button type="submit" loading={submitting} disabled={submitting}>
                  <Send className="h-4 w-4" />
                  {submitting ? "Starting workflow…" : "Launch investigation"}
                </Button>
              </div>
            </form>
          </CardBody>
        </Card>

        <div className="space-y-4">
          <Card>
            <CardHeader title="What happens next" subtitle="The real, staged pipeline" icon={<Workflow className="h-4 w-4" />} />
            <CardBody className="space-y-3">
              {[
                ["Interpret", "Classify incident type, severity and business impact. Ask for clarification if the request is genuinely ambiguous."],
                ["Plan", "Generate a task plan routed across specialist agents, then retrieve enterprise knowledge."],
                ["Investigate", "Invoke allowlisted diagnostic tools with retries, timeouts and graceful degradation."],
                ["Verify", "Extract factual claims and check each one against retrieved documents and tool output."],
                ["Approve", "Sensitive actions pause until an administrator or approver in your organisation approves the exact parameter set."],
                ["Report", "Produce an evidence-cited report that separates recommended, executed and verified outcomes."],
              ].map(([title, body], index) => (
                <motion.div
                  key={title}
                  initial={{ opacity: 0, y: 6 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ delay: index * 0.05 }}
                  className="flex gap-3"
                >
                  <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-sky-pale text-[10px] font-semibold text-storm">
                    {index + 1}
                  </span>
                  <div>
                    <p className="text-[12.5px] font-semibold text-storm">{title}</p>
                    <p className="mt-0.5 text-[11.5px] leading-relaxed text-slate-500">{body}</p>
                  </div>
                </motion.div>
              ))}
            </CardBody>
          </Card>

          <Card className="border-amber-200/80 shadow-[0_0_0_3px_rgba(251,191,36,0.08)]">
            <CardHeader
              title="Try an example"
              subtitle={`Tailored for ${user?.name ?? "you"} · ${roleLabel(user?.role)}`}
              icon={<Lightbulb className="h-4 w-4" />}
              action={<Badge tone="warning">one click</Badge>}
            />
            <CardBody className="space-y-2">
              {examples.map((example) => (
                <button
                  key={example.title}
                  type="button"
                  onClick={() => {
                    setRequest(example.body);
                    setServices(example.services);
                    setContext(example.context);
                  }}
                  className="group flex w-full items-center justify-between gap-2 rounded-lg border border-border bg-white px-3 py-2 text-left transition-colors hover:border-amber-300 hover:bg-amber-50"
                >
                  <span className="min-w-0">
                    <span className="block text-[12px] font-medium text-storm">{example.title}</span>
                    <span className="mt-0.5 block truncate text-[11px] text-slate-500">{example.body}</span>
                  </span>
                  <ArrowRight className="h-3.5 w-3.5 shrink-0 text-slate-400 group-hover:text-amber-700" />
                </button>
              ))}
              <p className="pt-1 text-[10.5px] leading-relaxed text-slate-400">
                Examples are scoped to your role. The ambiguous one demonstrates the highlighted clarification flow.
              </p>
            </CardBody>
          </Card>

          <div className="flex items-start gap-2 px-1 text-[11px] leading-relaxed text-slate-500">
            <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <p>
              Demonstration data is fictional and labelled. Investigations use Gemini when a key is configured;
              otherwise they run in a clearly labelled deterministic mode rather than pretending to call a model.
            </p>
          </div>
        </div>
      </div>

      <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
        {[
          { icon: <BrainCircuit className="h-4 w-4" />, title: "Grounded reasoning", body: "Claims without evidence are removed, not softened." },
          { icon: <Layers className="h-4 w-4" />, title: "Dynamic planning", body: "No hard-coded per-incident script; the plan adapts to the request." },
          { icon: <Sparkles className="h-4 w-4" />, title: "Honest metrics", body: "Latency, tokens and groundedness come from real persisted runs." },
        ].map((item) => (
          <Card key={item.title} className="p-4">
            <div className="flex items-center gap-2 text-steel-dark">{item.icon}<span className="text-[12px] font-semibold text-storm">{item.title}</span></div>
            <p className="mt-1 text-[11.5px] leading-relaxed text-slate-500">{item.body}</p>
          </Card>
        ))}
      </div>

      <div className="mt-4 flex items-center justify-between rounded-xl border border-border bg-white px-4 py-3">
        <p className="text-[11.5px] text-slate-500">
          Accessibility: every control is keyboard reachable, respects reduced motion and meets contrast requirements.
        </p>
        <Badge tone="sky">Dark sidebar · pale sky workspace</Badge>
      </div>
    </div>
  );
}
