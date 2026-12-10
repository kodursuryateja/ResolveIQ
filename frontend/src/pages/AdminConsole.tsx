import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Building2,
  CheckCircle2,
  ClipboardCheck,
  Plus,
  Search,
  ShieldCheck,
  Trash2,
  Users,
  Wrench,
  XCircle,
} from "lucide-react";
import { PageHeader } from "../components/layout/AppShell";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  Dialog,
  ErrorNotice,
  Input,
  Label,
  Select,
  Skeleton,
} from "../components/ui/primitives";
import { RoleBadge, roleLabel } from "../components/domain";
import { JobTitleCombobox } from "../components/JobTitleCombobox";
import { useAuth } from "../lib/auth";
import { api, ApiError } from "../lib/api";
import { formatDate } from "../lib/format";
import type {
  AdminOrganization,
  AdminUserCreate,
  AdminUserUpdate,
  Role,
  RoleDecision,
  User,
  Vendor,
} from "../lib/types";

const ROLES: Role[] = ["customer", "responder", "approver", "vendor", "admin"];
type Tab = "users" | "requests" | "vendors" | "organization";

export function AdminConsolePage() {
  const { user } = useAuth();
  const [tab, setTab] = useState<Tab>("users");
  const [users, setUsers] = useState<User[]>([]);
  const [roleRequests, setRoleRequests] = useState<User[]>([]);
  const [vendors, setVendors] = useState<Vendor[]>([]);
  const [org, setOrg] = useState<AdminOrganization | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [roleFilter, setRoleFilter] = useState("");

  const [createOpen, setCreateOpen] = useState(false);
  const [editUser, setEditUser] = useState<User | null>(null);
  const [vendorOpen, setVendorOpen] = useState(false);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [userRows, requestRows, vendorRows, organization] = await Promise.all([
        api<User[]>("/admin/users?limit=300"),
        api<User[]>("/admin/role-requests?status=pending"),
        api<Vendor[]>("/admin/vendors"),
        api<AdminOrganization>("/admin/organization"),
      ]);
      setUsers(userRows);
      setRoleRequests(requestRows);
      setVendors(vendorRows);
      setOrg(organization);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to load administration data");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const filtered = useMemo(() => {
    const needle = search.trim().toLowerCase();
    return users.filter((member) => {
      if (roleFilter && member.role !== roleFilter) return false;
      if (!needle) return true;
      return member.name.toLowerCase().includes(needle) || member.email.toLowerCase().includes(needle);
    });
  }, [users, search, roleFilter]);

  const roleCounts = useMemo(() => {
    const counts = new Map<string, number>();
    for (const member of users) counts.set(member.role, (counts.get(member.role) ?? 0) + 1);
    return counts;
  }, [users]);

  const handleError = (err: unknown, fallback: string) => {
    setError(err instanceof ApiError ? err.message : fallback);
  };

  const flash = (message: string) => {
    setNotice(message);
    window.setTimeout(() => setNotice(null), 4000);
  };

  const decideRole = async (member: User, decision: RoleDecision) => {
    setBusy(true);
    setError(null);
    try {
      await api(`/admin/role-requests/${member.id}/decision`, {
        method: "POST",
        body: decision,
      });
      flash(
        decision.decision === "approve"
          ? `${member.name} approved as ${roleLabel((decision.role ?? member.requested_role ?? "customer") as Role)}.`
          : `${member.name}'s role request was rejected; their assigned role is unchanged.`,
      );
      await load();
    } catch (err) {
      handleError(err, "Unable to record the role decision");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-[1300px]">
      <PageHeader
        eyebrow="Administration"
        title="Organisation console"
        description={`${org?.name ?? user?.org_name ?? "Organisation"} · Users, privileged roles and vendors are scoped to this tenant only.`}
        actions={
          tab === "users" ? (
            <Button size="sm" onClick={() => setCreateOpen(true)}>
              <Plus className="h-4 w-4" /> Add user
            </Button>
          ) : tab === "vendors" ? (
            <Button size="sm" onClick={() => setVendorOpen(true)}>
              <Plus className="h-4 w-4" /> Add vendor
            </Button>
          ) : undefined
        }
      />
      {error ? <ErrorNotice message={error} className="mb-4" /> : null}
      {notice ? (
        <div className="mb-4 flex items-center gap-2 rounded-xl border border-green-200 bg-green-50 px-3 py-2 text-[12px] text-green-800">
          <CheckCircle2 className="h-3.5 w-3.5" /> {notice}
        </div>
      ) : null}

      <div className="mb-4 flex flex-wrap items-center gap-1 rounded-lg border border-border bg-white p-1">
        {(
          [
            ["users", "Users & roles", <Users key="u" className="h-3.5 w-3.5" />],
            ["requests", "Role requests", <ClipboardCheck key="r" className="h-3.5 w-3.5" />],
            ["vendors", "Vendors", <Wrench key="v" className="h-3.5 w-3.5" />],
            ["organization", "Organisation", <Building2 key="o" className="h-3.5 w-3.5" />],
          ] as const
        ).map(([key, label, icon]) => (
          <button
            key={key}
            onClick={() => setTab(key)}
            className={
              "inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-[12.5px] font-medium transition-colors " +
              (tab === key ? "bg-ice text-storm" : "text-slate-500 hover:text-storm")
            }
          >
            {icon}
            {label}
          </button>
        ))}
      </div>

      {loading ? (
        <Skeleton className="h-72 w-full" />
      ) : tab === "users" ? (
        <Card>
          <div className="flex flex-col gap-3 border-b border-border px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="relative max-w-sm flex-1">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search name or email…" className="pl-9" aria-label="Search users" />
            </div>
            <Select value={roleFilter} onChange={(e) => setRoleFilter(e.target.value)} className="h-9 w-48 text-[12px]">
              <option value="">All roles</option>
              {ROLES.map((role) => (
                <option key={role} value={role}>{roleLabel(role)}</option>
              ))}
            </Select>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[1120px] text-left">
              <thead>
                <tr className="border-b border-border bg-ice/60 text-[10.5px] uppercase tracking-wide text-slate-500">
                  <th className="px-4 py-2.5 font-semibold">Member</th>
                  <th className="px-4 py-2.5 font-semibold">Job title</th>
                  <th className="px-4 py-2.5 font-semibold">Requested role</th>
                  <th className="px-4 py-2.5 font-semibold">Assigned role</th>
                  <th className="px-4 py-2.5 font-semibold">Organisation</th>
                  <th className="px-4 py-2.5 font-semibold">Account</th>
                  <th className="px-4 py-2.5 font-semibold">Approval</th>
                  <th className="px-4 py-2.5 font-semibold">Last login</th>
                  <th className="px-4 py-2.5" />
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filtered.map((member) => {
                  const vendor = vendors.find((v) => v.id === member.vendor_id);
                  return (
                    <tr key={member.id} className="hover:bg-ice/60">
                      <td className="px-4 py-3">
                        <p className="text-[12.5px] font-medium text-storm">{member.name}</p>
                        <p className="text-[11px] text-slate-500">{member.email}</p>
                      </td>
                      <td className="px-4 py-3">
                        <p className="text-[11.5px] text-slate-600">{member.title ?? "—"}</p>
                        {vendor ? <p className="text-[10px] text-slate-400">{vendor.name}</p> : null}
                      </td>
                      <td className="px-4 py-3 text-[11.5px] text-slate-600">
                        {member.requested_role ? roleLabel(member.requested_role as Role) : "—"}
                      </td>
                      <td className="px-4 py-3"><RoleBadge role={member.role} /></td>
                      <td className="px-4 py-3 text-[11.5px] text-slate-600">{member.org_name ?? "—"}</td>
                      <td className="px-4 py-3">
                        <Badge tone={member.is_active ? "success" : "critical"}>{member.is_active ? "active" : "inactive"}</Badge>
                        {member.is_demo ? <Badge tone="warning" className="ml-1">demo</Badge> : null}
                      </td>
                      <td className="px-4 py-3">
                        <Badge
                          tone={
                            member.role_status === "pending"
                              ? "warning"
                              : member.role_status === "rejected"
                                ? "critical"
                                : "success"
                          }
                        >
                          {member.role_status ?? "approved"}
                        </Badge>
                      </td>
                      <td className="px-4 py-3 text-[11px] text-slate-500">{member.last_login_at ? formatDate(member.last_login_at) : "never"}</td>
                      <td className="px-4 py-3 text-right">
                        <Button variant="outline" size="sm" onClick={() => setEditUser(member)}>Edit</Button>
                        {member.id !== user?.id ? (
                          <button
                            onClick={async () => {
                              if (!window.confirm(`Deactivate ${member.name}? Their live sessions stop immediately.`)) return;
                              setBusy(true);
                              try {
                                await api(`/admin/users/${member.id}`, { method: "DELETE" });
                                flash(`${member.name} deactivated.`);
                                await load();
                              } catch (err) {
                                handleError(err, "Unable to deactivate the user");
                              } finally {
                                setBusy(false);
                              }
                            }}
                            className="ml-2 rounded-md p-1.5 text-slate-400 hover:bg-red-50 hover:text-critical"
                            aria-label={`Deactivate ${member.name}`}
                            disabled={busy}
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        ) : null}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="border-t border-border px-4 py-2.5 text-[11px] text-slate-500">
            {filtered.length} of {users.length} members · {roleCounts.get("admin") ?? 0} administrators · {roleCounts.get("responder") ?? 0} responders · {roleCounts.get("approver") ?? 0} approvers
          </div>
        </Card>
      ) : tab === "requests" ? (
        <Card>
          <CardHeader
            title="Pending role requests"
            subtitle="A job title can request a role, but only an administrator grants it."
            icon={<ClipboardCheck className="h-4 w-4" />}
            action={<Badge tone={roleRequests.length ? "warning" : "success"}>{roleRequests.length} pending</Badge>}
          />
          {roleRequests.length === 0 ? (
            <div className="px-5 py-10 text-center text-[12.5px] text-slate-500">
              No role requests are waiting. Self-registered users stay business users until they request a
              specialist title from their profile.
            </div>
          ) : (
            <div className="divide-y divide-border">
              {roleRequests.map((member) => (
                <div key={member.id} className="flex flex-col gap-3 px-5 py-4 sm:flex-row sm:items-start sm:justify-between">
                  <div className="min-w-0">
                    <p className="text-[12.5px] font-medium text-storm">{member.name}</p>
                    <p className="text-[11px] text-slate-500">{member.email} · {member.org_name ?? "—"}</p>
                    <p className="mt-1 text-[11.5px] text-slate-600">
                      Job title <strong>{member.title ?? "—"}</strong> requests{" "}
                      <strong>{roleLabel((member.requested_role ?? "customer") as Role)}</strong>.
                      Currently assigned <strong>{roleLabel(member.role)}</strong>.
                    </p>
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={busy}
                      onClick={() => {
                        if (!window.confirm(`Reject ${member.name}'s request? Their assigned role stays unchanged.`)) return;
                        void decideRole(member, { decision: "reject" });
                      }}
                    >
                      <XCircle className="h-3.5 w-3.5" /> Reject
                    </Button>
                    <Button
                      size="sm"
                      disabled={busy}
                      onClick={() => void decideRole(member, {
                        decision: "approve",
                        role: (member.requested_role ?? "customer") as Role,
                      })}
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" /> Approve {roleLabel((member.requested_role ?? "customer") as Role)}
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          )}
          <p className="border-t border-border px-5 py-3 text-[11px] leading-relaxed text-slate-500">
            Approval is enforced by the API using your assigned administrator role. Approving a vendor request
            still requires the account to be linked to one of this organisation&apos;s vendors.
          </p>
        </Card>
      ) : tab === "vendors" ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {vendors.length === 0 ? (
            <Card className="p-6 text-center text-[12.5px] text-slate-500">No vendors have been registered for this organisation.</Card>
          ) : (
            vendors.map((vendor) => (
              <Card key={vendor.id}>
                <CardHeader
                  title={vendor.name}
                  subtitle={vendor.service_category}
                  icon={<Wrench className="h-4 w-4" />}
                  action={vendor.is_demo ? <Badge tone="warning">demo</Badge> : <Badge tone="success">active</Badge>}
                />
                <CardBody className="space-y-2 pt-4">
                  <div className="flex items-center justify-between text-[11.5px]">
                    <span className="text-slate-500">Contact</span>
                    <span className="text-storm">{vendor.contact_email ?? "—"}</span>
                  </div>
                  <div className="flex items-center justify-between text-[11.5px]">
                    <span className="text-slate-500">Assigned members</span>
                    <span className="text-storm">{users.filter((u) => u.vendor_id === vendor.id).length}</span>
                  </div>
                  <div className="flex items-center justify-between text-[11.5px]">
                    <span className="text-slate-500">Status</span>
                    <Badge tone="success">{vendor.status}</Badge>
                  </div>
                </CardBody>
              </Card>
            ))
          )}
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <Card>
            <CardHeader title="Tenant record" subtitle="Isolation boundary for every business record" icon={<Building2 className="h-4 w-4" />} />
            <CardBody className="space-y-2 pt-4">
              <Row label="Name" value={org?.name} />
              <Row label="Slug" value={org?.slug} />
              <Row label="Organisation ID" value={org?.id} mono />
              <Row label="Plan" value={org?.plan_code} />
              <Row label="Status" value={org?.status} />
              <Row label="Join code" value={org?.registration_code} mono />
              <Row label="Demonstration" value={org?.is_demo ? "yes" : "no"} />
              <p className="pt-1 text-[10.5px] leading-relaxed text-slate-400">
                Self-registration with this join code creates a business user only. Privileged roles are assigned here by
                an administrator.
              </p>
            </CardBody>
          </Card>
          <Card>
            <CardHeader title="Membership summary" subtitle="Scoped to this organisation" icon={<ShieldCheck className="h-4 w-4" />} />
            <CardBody className="space-y-2 pt-4">
              {ROLES.map((role) => (
                <div key={role} className="flex items-center justify-between text-[11.5px]">
                  <span className="text-slate-600">{roleLabel(role)}</span>
                  <span className="mono text-storm">{roleCounts.get(role) ?? 0}</span>
                </div>
              ))}
              <div className="mt-2 flex items-center justify-between border-t border-border pt-2 text-[11.5px]">
                <span className="text-slate-600">Total members</span>
                <span className="mono text-storm">{users.length}</span>
              </div>
            </CardBody>
          </Card>
        </div>
      )}

      <CreateUserDialog
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        vendors={vendors}
        onCreated={async () => {
          setCreateOpen(false);
          flash("User created with the selected role.");
          await load();
        }}
        onError={(err) => handleError(err, "Unable to create the user")}
      />

      <EditUserDialog
        userRecord={editUser}
        vendors={vendors}
        onClose={() => setEditUser(null)}
        onSaved={async (message) => {
          setEditUser(null);
          flash(message);
          await load();
        }}
        onError={(err) => handleError(err, "Unable to update the user")}
      />

      <CreateVendorDialog
        open={vendorOpen}
        onClose={() => setVendorOpen(false)}
        onCreated={async () => {
          setVendorOpen(false);
          flash("Vendor registered.");
          await load();
        }}
        onError={(err) => handleError(err, "Unable to create the vendor")}
      />
    </div>
  );
}

function Row({ label, value, mono }: { label: string; value?: string | null; mono?: boolean }) {
  return (
    <div className="flex items-center justify-between gap-2 border-b border-border py-1.5 last:border-0">
      <span className="text-[11.5px] text-slate-500">{label}</span>
      <span className={mono ? "mono break-all text-right text-[11px] text-storm" : "text-right text-[12px] text-storm"}>{value ?? "—"}</span>
    </div>
  );
}

function CreateUserDialog({
  open,
  onClose,
  vendors,
  onCreated,
  onError,
}: {
  open: boolean;
  onClose: () => void;
  vendors: Vendor[];
  onCreated: () => Promise<void>;
  onError: (err: unknown) => void;
}) {
  const [form, setForm] = useState<AdminUserCreate>({
    name: "",
    email: "",
    password: "",
    role: "customer",
    job_title_id: "business_user",
    custom_job_title: "",
  });
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (open) {
      setForm({
        name: "",
        email: "",
        password: "",
        role: "customer",
        job_title_id: "business_user",
        custom_job_title: "",
      });
    }
  }, [open]);

  const submit = async () => {
    setBusy(true);
    try {
      await api("/admin/users", { method: "POST", body: form });
      await onCreated();
    } catch (err) {
      onError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Add organisation member"
      description="Only administrators can assign privileged roles."
      footer={
        <>
          <Button variant="ghost" size="sm" onClick={onClose}>Cancel</Button>
          <Button size="sm" loading={busy} onClick={submit} disabled={!form.name || !form.email || form.password.length < 10}>Create user</Button>
        </>
      }
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <Label htmlFor="new-name">Full name</Label>
          <Input id="new-name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
        </div>
        <div>
          <Label htmlFor="new-email">Work email</Label>
          <Input id="new-email" type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
        </div>
        <div>
          <Label htmlFor="new-password" hint="10+ chars">Temporary password</Label>
          <Input id="new-password" type="password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
        </div>
        <div>
          <Label htmlFor="new-role">Role</Label>
          <Select id="new-role" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value as Role })}>
            {ROLES.map((role) => <option key={role} value={role}>{roleLabel(role)}</option>)}
          </Select>
        </div>
        <div className="sm:col-span-2">
          <JobTitleCombobox
            id="new-job-title"
            value={form.job_title_id ?? null}
            onChange={(next) => setForm({ ...form, job_title_id: next })}
            customTitle={form.custom_job_title ?? ""}
            onCustomTitleChange={(next) => setForm({ ...form, custom_job_title: next })}
            hint="Requests a role; the assigned role below wins"
          />
        </div>
        {form.role === "vendor" ? (
          <div>
            <Label htmlFor="new-vendor">Vendor</Label>
            <Select id="new-vendor" value={form.vendor_id ?? ""} onChange={(e) => setForm({ ...form, vendor_id: e.target.value || null })}>
              <option value="">Select vendor…</option>
              {vendors.map((vendor) => <option key={vendor.id} value={vendor.id}>{vendor.name}</option>)}
            </Select>
          </div>
        ) : null}
      </div>
      <p className="mt-3 rounded-lg bg-ice px-3 py-2 text-[11px] leading-relaxed text-slate-600">
        The new user must change this temporary password. Role changes invalidate their existing sessions.
      </p>
    </Dialog>
  );
}

function EditUserDialog({
  userRecord,
  vendors,
  onClose,
  onSaved,
  onError,
}: {
  userRecord: User | null;
  vendors: Vendor[];
  onClose: () => void;
  onSaved: (message: string) => Promise<void>;
  onError: (err: unknown) => void;
}) {
  const [form, setForm] = useState<AdminUserUpdate>({});
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (userRecord) {
      setForm({
        name: userRecord.name,
        role: userRecord.role,
        job_title_id: userRecord.job_title_id ?? null,
        custom_job_title: "",
        is_active: userRecord.is_active,
        vendor_id: userRecord.vendor_id ?? null,
      });
    }
  }, [userRecord]);

  const submit = async () => {
    if (!userRecord) return;
    setBusy(true);
    try {
      await api(`/admin/users/${userRecord.id}`, { method: "PATCH", body: form });
      await onSaved(`${userRecord.name} updated. Existing sessions were revoked.`);
    } catch (err) {
      onError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog
      open={Boolean(userRecord)}
      onClose={onClose}
      title={userRecord ? `Edit ${userRecord.name}` : "Edit user"}
      description={userRecord?.email}
      footer={
        <>
          <Button variant="ghost" size="sm" onClick={onClose}>Cancel</Button>
          <Button size="sm" loading={busy} onClick={submit}>Save changes</Button>
        </>
      }
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <Label htmlFor="edit-name">Full name</Label>
          <Input id="edit-name" value={form.name ?? ""} onChange={(e) => setForm({ ...form, name: e.target.value })} />
        </div>
        <div className="sm:col-span-2">
          <JobTitleCombobox
            id="edit-job-title"
            value={form.job_title_id ?? null}
            onChange={(next) => setForm({ ...form, job_title_id: next })}
            customTitle={form.custom_job_title ?? ""}
            onCustomTitleChange={(next) => setForm({ ...form, custom_job_title: next })}
            hint="Independent of the assigned role"
          />
        </div>
        <div>
          <Label htmlFor="edit-role">Role</Label>
          <Select id="edit-role" value={form.role ?? "customer"} onChange={(e) => setForm({ ...form, role: e.target.value as Role })}>
            {ROLES.map((role) => <option key={role} value={role}>{roleLabel(role)}</option>)}
          </Select>
        </div>
        <div>
          <Label htmlFor="edit-active">Account status</Label>
          <Select id="edit-active" value={form.is_active ? "active" : "inactive"} onChange={(e) => setForm({ ...form, is_active: e.target.value === "active" })}>
            <option value="active">Active</option>
            <option value="inactive">Inactive</option>
          </Select>
        </div>
        {form.role === "vendor" ? (
          <div className="sm:col-span-2">
            <Label htmlFor="edit-vendor">Vendor</Label>
            <Select id="edit-vendor" value={form.vendor_id ?? ""} onChange={(e) => setForm({ ...form, vendor_id: e.target.value || null })}>
              <option value="">Select vendor…</option>
              {vendors.map((vendor) => <option key={vendor.id} value={vendor.id}>{vendor.name}</option>)}
            </Select>
          </div>
        ) : null}
      </div>
      <p className="mt-3 rounded-lg bg-ice px-3 py-2 text-[11px] leading-relaxed text-slate-600">
        Saving a role or status change increments the account token version, so every live session is revoked and the user
        must sign in again.
      </p>
    </Dialog>
  );
}

function CreateVendorDialog({
  open,
  onClose,
  onCreated,
  onError,
}: {
  open: boolean;
  onClose: () => void;
  onCreated: () => Promise<void>;
  onError: (err: unknown) => void;
}) {
  const [name, setName] = useState("");
  const [category, setCategory] = useState("infrastructure");
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (open) {
      setName("");
      setCategory("infrastructure");
      setEmail("");
    }
  }, [open]);

  const submit = async () => {
    setBusy(true);
    try {
      await api("/admin/vendors", { method: "POST", body: { name, service_category: category, contact_email: email || null } });
      await onCreated();
    } catch (err) {
      onError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Register vendor"
      description="Vendors can only see requests explicitly assigned to them."
      footer={
        <>
          <Button variant="ghost" size="sm" onClick={onClose}>Cancel</Button>
          <Button size="sm" loading={busy} onClick={submit} disabled={name.trim().length < 2}>Create vendor</Button>
        </>
      }
    >
      <div className="space-y-3">
        <div>
          <Label htmlFor="vendor-name">Vendor name</Label>
          <Input id="vendor-name" value={name} onChange={(e) => setName(e.target.value)} />
        </div>
        <div>
          <Label htmlFor="vendor-category">Service category</Label>
          <Input id="vendor-category" value={category} onChange={(e) => setCategory(e.target.value)} placeholder="cloud infrastructure" />
        </div>
        <div>
          <Label htmlFor="vendor-email">Contact email</Label>
          <Input id="vendor-email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="ops@vendor.example" />
        </div>
        <p className="rounded-lg bg-ice px-3 py-2 text-[11px] text-slate-600">
          No credentials are created for the vendor. To give a person vendor access, add a user with the vendor role and
          link them to this vendor.
        </p>
      </div>
    </Dialog>
  );
}
