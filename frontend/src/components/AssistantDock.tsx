import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import {
  ArrowUpRight,
  Bot,
  Loader2,
  Send,
  ShieldCheck,
  Sparkles,
  UserRound,
  X,
} from "lucide-react";
import { api, ApiError } from "../lib/api";
import { useAuth } from "../lib/auth";
import type { AssistantOverview, AssistantReply, AssistantSuggestion } from "../lib/types";
import { roleLabel } from "./domain";
import { Badge, Button } from "./ui/primitives";

interface Message {
  id: number;
  role: "user" | "assistant";
  text: string;
  mode?: "live" | "deterministic";
  links?: { label: string; href: string }[];
  suggestions?: AssistantSuggestion[];
}

let messageId = 0;

function nextId() {
  messageId += 1;
  return messageId;
}

export function AssistantDock() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [overview, setOverview] = useState<AssistantOverview | null>(null);
  const [loading, setLoading] = useState(false);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  const loadOverview = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api<AssistantOverview>("/assistant");
      setOverview(data);
      setMessages((prev) =>
        prev.length === 0
          ? [
              {
                id: nextId(),
                role: "assistant",
                text: data.greeting,
                mode: data.mode,
                suggestions: data.suggestions,
              },
            ]
          : prev,
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The assistant is unavailable right now.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (open && !overview && !loading) void loadOverview();
  }, [open, overview, loading, loadOverview]);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages.length, sending, open]);

  const send = useCallback(
    async (text: string) => {
      const message = text.trim();
      if (!message || sending) return;
      setInput("");
      setError(null);
      setMessages((prev) => [...prev, { id: nextId(), role: "user", text: message }]);
      setSending(true);
      try {
        const reply = await api<AssistantReply>("/assistant/chat", {
          method: "POST",
          body: { message },
        });
        setMessages((prev) => [
          ...prev,
          {
            id: nextId(),
            role: "assistant",
            text: reply.reply,
            mode: reply.mode,
            links: reply.links,
            suggestions: reply.suggestions,
          },
        ]);
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "The assistant could not answer just now.");
      } finally {
        setSending(false);
      }
    },
    [sending],
  );

  const follow = (href: string) => {
    setOpen(false);
    navigate(href);
  };

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        className="fixed bottom-5 right-5 z-40 flex items-center gap-2 rounded-full bg-storm-deep px-4 py-3 text-[12.5px] font-semibold text-white shadow-lift ring-1 ring-white/10 transition-transform hover:scale-[1.02] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-steel"
        aria-label={open ? "Close AI assistant" : "Open AI assistant"}
        aria-expanded={open}
      >
        <span className="relative flex h-6 w-6 items-center justify-center rounded-full bg-white/10">
          <Sparkles className="h-3.5 w-3.5 text-amber-200" />
          <span className="absolute -right-0.5 -top-0.5 h-2 w-2 animate-pulse rounded-full bg-emerald-400" />
        </span>
        Ask ResolveIQ
      </button>

      <AnimatePresence>
        {open ? (
          <motion.section
            initial={{ opacity: 0, y: 12, scale: 0.98 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 12, scale: 0.98 }}
            transition={{ duration: 0.16 }}
            className="fixed bottom-[76px] right-5 z-50 flex max-h-[min(640px,calc(100vh-104px))] w-[390px] max-w-[calc(100vw-24px)] flex-col overflow-hidden rounded-2xl border border-border bg-white shadow-lift"
            role="dialog"
            aria-label="ResolveIQ assistant"
          >
            <header className="flex items-start justify-between gap-3 bg-storm-deep px-4 py-3 text-white">
              <div className="min-w-0">
                <p className="flex items-center gap-1.5 text-[13px] font-semibold">
                  <Bot className="h-4 w-4 text-steel" /> Ask ResolveIQ
                  {overview ? (
                    <Badge tone={overview.mode === "live" ? "success" : "warning"} className="ml-1">
                      {overview.mode === "live" ? "live model" : "rules"}
                    </Badge>
                  ) : null}
                </p>
                <p className="mt-0.5 truncate text-[10.5px] text-slate-300">
                  Tailored for {roleLabel(user?.role)} · {user?.org_name ?? "your organisation"}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setOpen(false)}
                className="rounded-md p-1.5 text-slate-300 hover:bg-white/10 hover:text-white"
                aria-label="Close assistant"
              >
                <X className="h-4 w-4" />
              </button>
            </header>

            <div ref={scrollRef} className="flex-1 space-y-3 overflow-y-auto bg-cloud/60 p-3" aria-live="polite">
              {loading ? (
                <p className="flex items-center gap-2 px-1 py-3 text-[12px] text-slate-500">
                  <Loader2 className="h-3.5 w-3.5 animate-spin" /> Loading your workspace…
                </p>
              ) : null}

              {messages.map((message) => (
                <MessageBubble
                  key={message.id}
                  message={message}
                  onFollow={follow}
                  onAsk={(prompt) => void send(prompt)}
                />
              ))}

              {sending ? (
                <div className="flex items-center gap-2 rounded-xl border border-border bg-white px-3 py-2 text-[11.5px] text-slate-500">
                  <Loader2 className="h-3.5 w-3.5 animate-spin" /> Reading your permitted records…
                </div>
              ) : null}

              {error ? (
                <p className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-[11.5px] text-critical">
                  {error}
                </p>
              ) : null}

              {overview && messages.length <= 1 ? (
                <div className="rounded-xl border border-amber-200 bg-amber-50/70 p-2.5">
                  <p className="mb-1.5 flex items-center gap-1.5 text-[10.5px] font-semibold uppercase tracking-wide text-amber-800">
                    <Sparkles className="h-3 w-3" /> Try an example
                  </p>
                  <div className="flex flex-wrap gap-1.5">
                    {overview.suggestions.map((suggestion) => (
                      <button
                        key={suggestion.title}
                        type="button"
                        onClick={() => void send(suggestion.prompt)}
                        className="rounded-full border border-amber-300/70 bg-white px-2.5 py-1 text-left text-[11px] font-medium text-amber-900 transition-colors hover:bg-amber-100"
                      >
                        {suggestion.title}
                      </button>
                    ))}
                  </div>
                </div>
              ) : null}
            </div>

            <form
              onSubmit={(event) => {
                event.preventDefault();
                void send(input);
              }}
              className="border-t border-border bg-white p-3"
            >
              <div className="flex items-end gap-2">
                <label htmlFor="assistant-input" className="sr-only">
                  Ask the assistant
                </label>
                <textarea
                  id="assistant-input"
                  value={input}
                  onChange={(event) => setInput(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" && !event.shiftKey) {
                      event.preventDefault();
                      void send(input);
                    }
                  }}
                  rows={2}
                  maxLength={1200}
                  placeholder="Ask about your requests, approvals or the workflow…"
                  className="min-h-[42px] flex-1 resize-none rounded-lg border border-border bg-white px-2.5 py-2 text-[12px] text-storm outline-none placeholder:text-slate-400 focus:border-steel focus:ring-2 focus:ring-steel/20"
                />
                <Button type="submit" size="sm" loading={sending} disabled={input.trim().length < 2}>
                  <Send className="h-3.5 w-3.5" />
                  <span className="sr-only">Send</span>
                </Button>
              </div>
              <p className="mt-1.5 flex items-center gap-1 text-[10px] text-slate-400">
                <ShieldCheck className="h-3 w-3" /> Read-only. State-changing actions always require a human approval.
              </p>
            </form>
          </motion.section>
        ) : null}
      </AnimatePresence>
    </>
  );
}

function MessageBubble({
  message,
  onFollow,
  onAsk,
}: {
  message: Message;
  onFollow: (href: string) => void;
  onAsk: (prompt: string) => void;
}) {
  if (message.role === "user") {
    return (
      <div className="flex justify-end">
        <div className="max-w-[85%] rounded-2xl rounded-br-sm bg-storm-deep px-3 py-2 text-[12px] leading-relaxed text-white">
          <span className="mb-0.5 flex items-center justify-end gap-1 text-[9.5px] uppercase tracking-wide text-slate-300">
            <UserRound className="h-2.5 w-2.5" /> you
          </span>
          <p className="whitespace-pre-line">{message.text}</p>
        </div>
      </div>
    );
  }
  return (
    <div className="flex gap-2">
      <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-steel/15 text-steel-dark">
        <Sparkles className="h-3 w-3" />
      </span>
      <div className="min-w-0 flex-1 rounded-2xl rounded-tl-sm border border-border bg-white px-3 py-2">
        <span className="mb-1 flex items-center gap-1 text-[9.5px] uppercase tracking-wide text-slate-400">
          assistant · {message.mode === "live" ? "live model" : "rules engine"}
        </span>
        <p className="whitespace-pre-line text-[12px] leading-relaxed text-storm">{message.text}</p>
        {message.links?.length ? (
          <div className="mt-2 flex flex-wrap gap-1.5">
            {message.links.map((link) => (
              <button
                key={link.href}
                type="button"
                onClick={() => onFollow(link.href)}
                className="inline-flex items-center gap-1 rounded-full border border-border bg-ice px-2 py-0.5 text-[10.5px] font-medium text-steel-dark hover:bg-sky-pale"
              >
                {link.label} <ArrowUpRight className="h-2.5 w-2.5" />
              </button>
            ))}
          </div>
        ) : null}
        {message.suggestions?.length ? (
          <div className="mt-2 flex flex-wrap gap-1">
            {message.suggestions.slice(0, 3).map((suggestion) => (
              <button
                key={`${message.id}-${suggestion.title}`}
                type="button"
                onClick={() => onAsk(suggestion.prompt)}
                className="rounded-full bg-cloud px-2 py-0.5 text-[10px] text-slate-600 hover:bg-ice"
              >
                {suggestion.title}
              </button>
            ))}
          </div>
        ) : null}
      </div>
    </div>
  );
}
