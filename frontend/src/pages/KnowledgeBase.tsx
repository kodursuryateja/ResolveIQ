import { useCallback, useEffect, useRef, useState } from "react";
import {
  BookOpen,
  Database,
  FileText,
  Layers,
  Loader2,
  RefreshCw,
  Search,
  Sparkles,
  Trash2,
  Upload,
  UploadCloud,
} from "lucide-react";
import { PageHeader } from "../components/layout/AppShell";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  Dialog,
  EmptyState,
  ErrorNotice,
  Input,
  Label,
  Select,
  Skeleton,
  Spinner,
} from "../components/ui/primitives";
import { useAuth } from "../lib/auth";
import { api, ApiError } from "../lib/api";
import { cn, formatDate, percent, truncate } from "../lib/format";
import type { DocumentPreview, KnowledgeDocument, KnowledgeHit, KnowledgeSearchResponse } from "../lib/types";

interface Stats {
  documents: number;
  indexed: number;
  chunks: number;
  backend: string;
  embeddings: string;
}

export function KnowledgeBasePage() {
  const { has } = useAuth();
  const [documents, setDocuments] = useState<KnowledgeDocument[]>([]);
  const [stats, setStats] = useState<Stats | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<KnowledgeHit[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [searchMeta, setSearchMeta] = useState<{ took_ms: number; backend: string } | null>(null);
  const [preview, setPreview] = useState<DocumentPreview | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [reseedBusy, setReseedBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [docs, s] = await Promise.all([
        api<KnowledgeDocument[]>("/knowledge/documents"),
        api<Stats>("/knowledge/stats"),
      ]);
      setDocuments(docs);
      setStats(s);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to load the knowledge base");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const categories = documents.reduce<Record<string, number>>((acc, doc) => {
    acc[doc.category] = (acc[doc.category] ?? 0) + 1;
    return acc;
  }, {});

  const search = async (event?: React.FormEvent) => {
    event?.preventDefault();
    if (query.trim().length < 2) return;
    setSearching(true);
    setError(null);
    try {
      const response = await api<KnowledgeSearchResponse>("/knowledge/search", {
        method: "POST",
        body: { query: query.trim(), top_k: 6 },
      });
      setResults(response.hits);
      setSearchMeta({ took_ms: response.took_ms, backend: response.backend });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Search failed");
    } finally {
      setSearching(false);
    }
  };

  const openPreview = async (document: KnowledgeDocument) => {
    setPreviewLoading(true);
    setPreview({ ...document, text_preview: "", chunks: [] });
    try {
      const detail = await api<DocumentPreview>(`/knowledge/documents/${document.id}`);
      setPreview(detail);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to load the document");
      setPreview(null);
    } finally {
      setPreviewLoading(false);
    }
  };

  const remove = async (document: KnowledgeDocument) => {
    if (!window.confirm(`Delete “${document.title}” and all of its vectors?`)) return;
    try {
      await api(`/knowledge/documents/${document.id}`, { method: "DELETE" });
      setNotice(`Deleted ${document.title}`);
      setPreview(null);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Delete failed");
    }
  };

  const reindex = async (document: KnowledgeDocument) => {
    try {
      await api(`/knowledge/documents/${document.id}/reindex`, { method: "POST" });
      setNotice(`Re-indexed ${document.title}`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Re-index failed");
    }
  };

  const reseed = async () => {
    if (!window.confirm("Re-index the fictional demonstration corpus?")) return;
    setReseedBusy(true);
    try {
      const res = await api<{ message: string }>("/knowledge/reseed", { method: "POST" });
      setNotice(res.message);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Reseed failed");
    } finally {
      setReseedBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-[1400px]">
      <PageHeader
        eyebrow="Knowledge base"
        title="Enterprise retrieval corpus"
        description="Documents are chunked, embedded and retrieved with citations. The seeded runbooks in this deployment are fictional and labelled as demonstration data."
        actions={
          has("knowledge:write") ? (
            <Button variant="outline" size="sm" onClick={reseed} loading={reseedBusy}>
              <RefreshCw className="h-4 w-4" /> Reseed demo corpus
            </Button>
          ) : undefined
        }
      />

      {error ? <ErrorNotice message={error} onRetry={load} className="mb-4" /> : null}
      {notice ? (
        <div className="mb-4 flex items-center justify-between gap-2 rounded-xl border border-green-200 bg-green-50 px-3 py-2 text-[12px] text-green-800">
          <span>{notice}</span>
          <button onClick={() => setNotice(null)} className="text-[11px] font-medium underline">
            Dismiss
          </button>
        </div>
      ) : null}

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {[
          ["Documents", stats?.documents ?? 0, <FileText className="h-4 w-4" />],
          ["Indexed", stats?.indexed ?? 0, <Layers className="h-4 w-4" />],
          ["Vector chunks", stats?.chunks ?? 0, <Database className="h-4 w-4" />],
          ["Vector backend", stats?.backend ?? "—", <Sparkles className="h-4 w-4" />],
        ].map(([label, value, icon]) => (
          <Card key={String(label)} className="p-4">
            <div className="flex items-center justify-between">
              <p className="label">{label}</p>
              <span className="text-steel-dark">{icon}</span>
            </div>
            <p className="mt-1.5 text-xl font-semibold capitalize text-storm-deep">{String(value)}</p>
          </Card>
        ))}
      </div>

      <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-[1.5fr_1fr]">
        <div className="space-y-4">
          <Card>
            <CardHeader title="Semantic search" subtitle="Retrieve the exact chunks the agents use" icon={<Search className="h-4 w-4" />} />
            <CardBody className="pt-4">
              <form onSubmit={search} className="flex gap-2">
                <div className="relative flex-1">
                  <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                  <Input
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    placeholder="e.g. payment gateway timeout connection pool runbook"
                    className="pl-9"
                    aria-label="Search knowledge"
                  />
                </div>
                <Button type="submit" loading={searching} disabled={query.trim().length < 2}>
                  Search
                </Button>
              </form>

              {results !== null ? (
                <div className="mt-4">
                  <div className="mb-2 flex items-center justify-between">
                    <p className="text-[11.5px] text-slate-500">
                      {results.length} result{results.length === 1 ? "" : "s"}
                      {searchMeta ? ` · ${searchMeta.took_ms} ms` : ""}
                    </p>
                    {searchMeta ? <Badge tone="steel">{searchMeta.backend}</Badge> : null}
                  </div>
                  {results.length === 0 ? (
                    <p className="rounded-lg border border-border bg-ice px-3 py-4 text-center text-[11.5px] text-slate-500">
                      No relevant chunks above the similarity threshold. The agents record this as a knowledge gap rather
                      than inventing an answer.
                    </p>
                  ) : (
                    <div className="space-y-2">
                      {results.map((hit) => (
                        <div key={hit.chunk_id} className="rounded-xl border border-border p-3">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <p className="text-[12px] font-medium text-storm">{hit.document_title}</p>
                            <div className="flex items-center gap-1">
                              {hit.is_fictional ? <Badge tone="warning">demo</Badge> : null}
                              <Badge tone="sky">{percent(hit.score, 0)} match</Badge>
                            </div>
                          </div>
                          <p className="mt-1 text-[11.5px] leading-relaxed text-slate-600">{truncate(hit.text, 300)}</p>
                          <p className="mt-1.5 text-[10px] text-slate-400">
                            {hit.citation} · {hit.category}
                          </p>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              ) : null}
            </CardBody>
          </Card>

          <Card>
            <CardHeader
              title="Corpus"
              subtitle={`${documents.length} document${documents.length === 1 ? "" : "s"} in the index`}
              icon={<BookOpen className="h-4 w-4" />}
            />
            {loading ? (
              <div className="space-y-2 p-4">
                {[0, 1, 2, 3].map((i) => (
                  <Skeleton key={i} className="h-12 w-full" />
                ))}
              </div>
            ) : documents.length === 0 ? (
              <EmptyState
                icon={<BookOpen className="h-5 w-5" />}
                title="No documents indexed"
                description="Upload a runbook or reseed the fictional demonstration corpus to give the agents knowledge to retrieve."
              />
            ) : (
              <div className="divide-y divide-border">
                {documents.map((document) => (
                  <div key={document.id} className="flex items-center gap-3 px-4 py-3">
                    <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-ice text-steel-dark">
                      <FileText className="h-4 w-4" />
                    </span>
                    <button onClick={() => void openPreview(document)} className="min-w-0 flex-1 text-left">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="truncate text-[12.5px] font-medium text-storm">{document.title}</span>
                        {document.is_fictional ? <Badge tone="warning">fictional</Badge> : null}
                        <Badge tone={document.status === "indexed" ? "success" : document.status === "failed" ? "critical" : "neutral"}>
                          {document.status}
                        </Badge>
                      </div>
                      <p className="mt-0.5 truncate text-[10.5px] text-slate-500">
                        {document.category} · {document.chunk_count} chunks · {(document.size_bytes / 1024).toFixed(1)} KB ·{" "}
                        {formatDate(document.created_at)}
                      </p>
                    </button>
                    {has("knowledge:write") ? (
                      <div className="flex shrink-0 items-center gap-1">
                        <button
                          onClick={() => reindex(document)}
                          className="rounded-md p-1.5 text-slate-400 transition-colors hover:bg-ice hover:text-storm"
                          aria-label={`Re-index ${document.title}`}
                          title="Re-index"
                        >
                          <RefreshCw className="h-3.5 w-3.5" />
                        </button>
                        <button
                          onClick={() => remove(document)}
                          className="rounded-md p-1.5 text-slate-400 transition-colors hover:bg-red-50 hover:text-critical"
                          aria-label={`Delete ${document.title}`}
                          title="Delete"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    ) : null}
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>

        <div className="space-y-4">
          {has("knowledge:write") ? <UploadCard onUploaded={load} /> : null}

          <Card>
            <CardHeader title="Retrieval pipeline" subtitle="How knowledge reaches the agents" icon={<Layers className="h-4 w-4" />} />
            <CardBody className="space-y-2.5 pt-4 text-[11.5px] leading-relaxed text-slate-600">
              {[
                ["Ingest", "PDF, Markdown, text and DOCX, with size and type validation."],
                ["Chunk", "Overlapping windows preserve procedural context across boundaries."],
                ["Embed", "Gemini embeddings when configured; otherwise a deterministic hashing fallback, labelled in the UI."],
                ["Retrieve", "Cosine similarity with a minimum-score gate; low-confidence retrieval is reported as a knowledge gap."],
                ["Cite", "Every retrieved chunk carries a stable citation id used by claim verification."],
              ].map(([title, body], index) => (
                <div key={title} className="flex gap-2.5">
                  <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-sky-pale text-[10px] font-semibold text-storm">
                    {index + 1}
                  </span>
                  <div>
                    <p className="font-semibold text-storm">{title}</p>
                    <p className="mt-0.5">{body}</p>
                  </div>
                </div>
              ))}
            </CardBody>
          </Card>

          {Object.keys(categories).length > 0 ? (
            <Card>
              <CardHeader title="Categories" subtitle="Corpus composition" icon={<Database className="h-4 w-4" />} />
              <CardBody className="space-y-1.5 pt-4">
                {Object.entries(categories).map(([category, count]) => (
                  <div key={category} className="flex items-center justify-between text-[11.5px]">
                    <span className="capitalize text-slate-600">{category.replace(/_/g, " ")}</span>
                    <span className="mono text-storm">{count}</span>
                  </div>
                ))}
              </CardBody>
            </Card>
          ) : null}
        </div>
      </div>

      <Dialog
        open={preview !== null}
        onClose={() => setPreview(null)}
        title={preview?.title ?? "Document"}
        description={preview ? `${preview.category} · ${preview.chunk_count} chunks · ${preview.filename}` : undefined}
        width="max-w-3xl"
      >
        {previewLoading ? (
          <div className="flex items-center justify-center gap-2 py-10 text-[12px] text-slate-500">
            <Spinner /> Loading document…
          </div>
        ) : preview ? (
          <div className="space-y-4">
            {preview.is_fictional ? (
              <div className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-[11.5px] text-amber-800">
                Fictional demonstration document. It is clearly labelled wherever it appears in a citation.
              </div>
            ) : null}
            <div>
              <p className="label mb-1">Chunk preview</p>
              <div className="max-h-[46vh] space-y-2 overflow-y-auto pr-1">
                {preview.chunks.slice(0, 12).map((chunk) => (
                  <div key={chunk.id} className="rounded-lg border border-border bg-ice p-2.5">
                    <p className="mono mb-1 text-[10px] text-slate-400">chunk {chunk.chunk_index + 1}</p>
                    <p className="whitespace-pre-wrap text-[11.5px] leading-relaxed text-slate-700">{chunk.text}</p>
                  </div>
                ))}
              </div>
            </div>
          </div>
        ) : null}
      </Dialog>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Upload                                                                     */
/* -------------------------------------------------------------------------- */
function UploadCard({ onUploaded }: { onUploaded: () => Promise<void> }) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState("general");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);

  const submit = async () => {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const form = new FormData();
      form.append("file", file);
      form.append("category", category);
      if (title.trim()) form.append("title", title.trim());
      await api("/knowledge/documents", { method: "POST", formData: form });
      setFile(null);
      setTitle("");
      if (inputRef.current) inputRef.current.value = "";
      await onUploaded();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Upload failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card>
      <CardHeader title="Upload a document" subtitle="PDF, Markdown, text or DOCX" icon={<UploadCloud className="h-4 w-4" />} />
      <CardBody className="space-y-3 pt-4">
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragging(false);
            const dropped = e.dataTransfer.files?.[0];
            if (dropped) setFile(dropped);
          }}
          className={cn(
            "flex flex-col items-center justify-center rounded-xl border-2 border-dashed px-4 py-6 text-center transition-colors",
            dragging ? "border-steel bg-sky-pale/50" : "border-border bg-ice/60",
          )}
        >
          {file ? (
            <>
              <FileText className="h-6 w-6 text-steel-dark" />
              <p className="mt-2 max-w-full truncate text-[12px] font-medium text-storm">{file.name}</p>
              <p className="text-[10.5px] text-slate-500">{(file.size / 1024).toFixed(1)} KB</p>
              <button onClick={() => setFile(null)} className="mt-1 text-[10.5px] font-medium text-critical underline">
                Remove
              </button>
            </>
          ) : (
            <>
              <Upload className="h-6 w-6 text-slate-400" />
              <p className="mt-2 text-[12px] font-medium text-storm">Drag a file here, or</p>
              <button
                onClick={() => inputRef.current?.click()}
                className="mt-1 text-[11.5px] font-semibold text-steel-dark underline"
              >
                choose a file
              </button>
              <p className="mt-1 text-[10.5px] text-slate-400">Maximum 8 MB</p>
            </>
          )}
          <input
            ref={inputRef}
            type="file"
            accept=".pdf,.txt,.md,.markdown,.docx"
            className="hidden"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          />
        </div>

        <div>
          <Label htmlFor="doc-title" hint="optional">Title</Label>
          <Input id="doc-title" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Payment gateway runbook" />
        </div>
        <div>
          <Label htmlFor="doc-category">Category</Label>
          <Select id="doc-category" value={category} onChange={(e) => setCategory(e.target.value)}>
            {["general", "runbook", "architecture", "postmortem", "policy", "api_reference", "on_call"].map((c) => (
              <option key={c} value={c}>{c.replace(/_/g, " ")}</option>
            ))}
          </Select>
        </div>
        {error ? <ErrorNotice title="Upload failed" message={error} /> : null}
        <Button className="w-full" size="sm" onClick={submit} disabled={!file} loading={busy}>
          {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Upload className="h-4 w-4" />}
          {busy ? "Indexing…" : "Upload and index"}
        </Button>
      </CardBody>
    </Card>
  );
}
