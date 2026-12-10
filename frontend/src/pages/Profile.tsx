import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Activity,
  CheckCircle2,
  KeyRound,
  Monitor,
  ShieldCheck,
  UserRound,
} from "lucide-react";
import { PageHeader } from "../components/layout/AppShell";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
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
import { formatDate, relativeTime, titleCase } from "../lib/format";
import type { ActivityEntry, User, UserSession } from "../lib/types";

const TIMEZONES = ["UTC", "Europe/London", "Europe/Berlin", "America/New_York", "America/Chicago", "Asia/Kolkata", "Asia/Singapore", "Australia/Sydney"];

export function ProfilePage() {
  const { user, refresh, logout } = useAuth();
  const navigate = useNavigate();
  const [profile, setProfile] = useState<User | null>(user);
  const [sessions, setSessions] = useState<UserSession[]>([]);
  const [activity, setActivity] = useState<ActivityEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const [name, setName] = useState(user?.name ?? "");
  const [jobTitleId, setJobTitleId] = useState<string | null>(user?.job_title_id ?? null);
  const [customJobTitle, setCustomJobTitle] = useState("");
  const [phone, setPhone] = useState(user?.phone ?? "");
  const [timezone, setTimezone] = useState(user?.timezone ?? "UTC");

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [changing, setChanging] = useState(false);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [me, sessionRows, activityRows] = await Promise.all([
        api<User>("/auth/profile"),
        api<UserSession[]>("/auth/sessions?limit=20"),
        api<ActivityEntry[]>("/auth/activity?limit=30"),
      ]);
      setProfile(me);
      setName(me.name);
      setJobTitleId(me.job_title_id ?? null);
      setPhone(me.phone ?? "");
      setTimezone(me.timezone ?? "UTC");
      setSessions(sessionRows);
      setActivity(activityRows);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to load your profile");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      if (!jobTitleId) {
        setError("Select a job title from the catalogue.");
        setSaving(false);
        return;
      }
      const next = await api<User>("/auth/profile", {
        method: "PATCH",
        body: {
          name: name.trim(),
          job_title_id: jobTitleId,
          custom_job_title: customJobTitle.trim() || null,
          phone: phone.trim() || null,
          timezone,
        },
      });
      setProfile(next);
      setNotice(
        next.role_status === "pending"
          ? "Profile updated. Your new job title requests a different role; an administrator must approve it."
          : "Profile updated.",
      );
      await refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to save your profile");
    } finally {
      setSaving(false);
    }
  };

  const changePassword = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (newPassword !== confirmPassword) {
      setError("The new passwords do not match.");
      return;
    }
    setChanging(true);
    try {
      await api("/auth/password", {
        method: "POST",
        body: { current_password: currentPassword, new_password: newPassword },
      });
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      await logout();
      navigate("/login", { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to change your password");
    } finally {
      setChanging(false);
    }
  };

  const revoke = async (sessionId: string) => {
    try {
      await api(`/auth/sessions/${sessionId}`, { method: "DELETE" });
      setSessions((prev) => prev.map((s) => (s.id === sessionId ? { ...s, revoked_at: new Date().toISOString() } : s)));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to revoke the session");
    }
  };

  if (loading) {
    return (
      <div className="mx-auto max-w-4xl space-y-4">
        <Skeleton className="h-9 w-64" />
        <Skeleton className="h-48 w-full" />
        <Skeleton className="h-48 w-full" />
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-4xl">
      <PageHeader
        eyebrow="My account"
        title={profile?.name ?? "Profile"}
        description={`${profile?.email ?? ""} · ${profile?.org_name ?? "Organisation"}`}
        actions={<RoleBadge role={profile?.role ?? "customer"} />}
      />
      {error ? <ErrorNotice message={error} className="mb-4" /> : null}
      {notice ? (
        <div className="mb-4 flex items-center gap-2 rounded-xl border border-green-200 bg-green-50 px-3 py-2 text-[12px] text-green-800">
          <CheckCircle2 className="h-3.5 w-3.5" /> {notice}
        </div>
      ) : null}
      {profile?.role_status === "pending" ? (
        <div className="mb-4 flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-[12px] text-amber-800">
          <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <span>
            Your job title requests the <strong>{roleLabel(profile.requested_role ?? "customer")}</strong> role.
            Your assigned role remains <strong>{roleLabel(profile.role)}</strong> until an organisation
            administrator approves the request.
          </span>
        </div>
      ) : profile?.role_status === "rejected" ? (
        <div className="mb-4 flex items-start gap-2 rounded-xl border border-border bg-ice px-3 py-2 text-[12px] text-slate-600">
          <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          Your role request was not approved. Your current permissions are unchanged.
        </div>
      ) : null}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader title="Profile details" subtitle="Visible only inside your organisation" icon={<UserRound className="h-4 w-4" />} />
          <CardBody>
            <form onSubmit={save} className="space-y-3">
              <div>
                <Label htmlFor="profile-name">Full name</Label>
                <Input id="profile-name" value={name} onChange={(e) => setName(e.target.value)} required />
              </div>
              <JobTitleCombobox
                id="profile-job-title"
                value={jobTitleId}
                onChange={setJobTitleId}
                customTitle={customJobTitle}
                onCustomTitleChange={setCustomJobTitle}
                hint="Changing this can request a role"
              />
              <div>
                <Label htmlFor="profile-phone">Phone</Label>
                <Input id="profile-phone" value={phone ?? ""} onChange={(e) => setPhone(e.target.value)} placeholder="Optional contact number" />
              </div>
              <div>
                <Label htmlFor="profile-tz">Timezone</Label>
                <Select id="profile-tz" value={timezone} onChange={(e) => setTimezone(e.target.value)}>
                  {TIMEZONES.map((tz) => (
                    <option key={tz} value={tz}>{tz}</option>
                  ))}
                </Select>
              </div>
              <div className="flex items-center justify-between pt-1">
                <span className="text-[11px] text-slate-400">Account ID <span className="mono">{profile?.id}</span></span>
                <Button type="submit" size="sm" loading={saving}>Save profile</Button>
              </div>
            </form>
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Password" subtitle="Changing it revokes every session" icon={<KeyRound className="h-4 w-4" />} />
          <CardBody>
            <form onSubmit={changePassword} className="space-y-3">
              <div>
                <Label htmlFor="current-password">Current password</Label>
                <Input id="current-password" type="password" autoComplete="current-password" value={currentPassword} onChange={(e) => setCurrentPassword(e.target.value)} required />
              </div>
              <div>
                <Label htmlFor="new-password" hint="10+ chars, upper, lower, digit">New password</Label>
                <Input id="new-password" type="password" autoComplete="new-password" value={newPassword} onChange={(e) => setNewPassword(e.target.value)} required />
              </div>
              <div>
                <Label htmlFor="confirm-password">Confirm new password</Label>
                <Input id="confirm-password" type="password" autoComplete="new-password" value={confirmPassword} onChange={(e) => setConfirmPassword(e.target.value)} required />
              </div>
              <Button type="submit" size="sm" variant="outline" loading={changing} disabled={!currentPassword || newPassword.length < 10}>
                Change password
              </Button>
            </form>
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Active sessions" subtitle="Server-side session records" icon={<Monitor className="h-4 w-4" />} />
          <CardBody className="space-y-2 pt-4">
            {sessions.length === 0 ? (
              <p className="text-[12px] text-slate-500">No sessions recorded.</p>
            ) : (
              sessions.map((session) => (
                <div key={session.id} className="flex items-start justify-between gap-2 rounded-lg border border-border bg-ice px-2.5 py-2">
                  <div className="min-w-0">
                    <p className="truncate text-[11.5px] font-medium text-storm">
                      {session.user_agent ? session.user_agent.slice(0, 60) : "Unknown client"}
                    </p>
                    <p className="mt-0.5 text-[10.5px] text-slate-500">
                      {session.ip ?? "unknown IP"} · started {relativeTime(session.created_at)}
                    </p>
                  </div>
                  {session.revoked_at ? (
                    <Badge tone="neutral">revoked</Badge>
                  ) : (
                    <Button variant="ghost" size="sm" onClick={() => revoke(session.id)}>Revoke</Button>
                  )}
                </div>
              ))
            )}
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Recent activity" subtitle="Your audit trail" icon={<Activity className="h-4 w-4" />} />
          <CardBody className="space-y-1.5 pt-4">
            {activity.length === 0 ? (
              <p className="text-[12px] text-slate-500">No activity recorded yet.</p>
            ) : (
              activity.slice(0, 12).map((entry) => (
                <div key={entry.id} className="flex items-start justify-between gap-2 border-b border-border py-1.5 last:border-0">
                  <div className="min-w-0">
                    <p className="truncate text-[11.5px] font-medium text-storm">{titleCase(entry.action.replace(/[._]/g, " "))}</p>
                    <p className="truncate text-[10.5px] text-slate-500">{entry.resource_type} {entry.resource_id ? `· ${entry.resource_id.slice(0, 12)}` : ""}</p>
                  </div>
                  <div className="shrink-0 text-right">
                    <Badge tone={entry.outcome === "ok" ? "success" : "critical"}>{entry.outcome}</Badge>
                    <p className="mt-0.5 text-[10px] text-slate-400">{formatDate(entry.ts)}</p>
                  </div>
                </div>
              ))
            )}
            <p className="mt-2 flex items-center gap-1.5 text-[10.5px] text-slate-400">
              <ShieldCheck className="h-3 w-3" /> Audit records are append-only.
            </p>
          </CardBody>
        </Card>
      </div>
    </div>
  );
}
