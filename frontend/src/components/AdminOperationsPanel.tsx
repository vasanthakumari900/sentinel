"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, getErrorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { KeyStatusResponse, RetentionStatusResponse, UserListItem } from "@/lib/types";
import {
  AlertCircle,
  Check,
  KeyRound,
  RefreshCw,
  Shield,
  Trash2,
  Unlock,
  UserPlus,
  Users,
} from "lucide-react";

const ROLE_OPTIONS = ["ADMINISTRATOR", "INVESTIGATOR", "VERIFICATION_OFFICER"];

export default function AdminOperationsPanel() {
  const { user: currentUser } = useAuth();
  const [users, setUsers] = useState<UserListItem[]>([]);
  const [retentionStatus, setRetentionStatus] = useState<RetentionStatusResponse | null>(null);
  const [keyStatus, setKeyStatus] = useState<KeyStatusResponse | null>(null);
  const [runtimeHealth, setRuntimeHealth] = useState<{
    database_dialect: string;
    rate_limiter: { status: string; configured_mode: string; redis_reachable: boolean | null; degraded_fallback_active: boolean };
    ocr_runtime: { pdf_native_extraction_ready: boolean; image_ocr_ready: boolean; tesseract_binary_found: boolean; easyocr_weights_present: boolean };
    advanced_verification: Record<string, string>;
  } | null>(null);

  const [usersError, setUsersError] = useState("");
  const [retentionError, setRetentionError] = useState("");
  const [keysError, setKeysError] = useState("");
  const [actionMsg, setActionMsg] = useState("");
  const [actionErr, setActionErr] = useState("");
  const [purgePreview, setPurgePreview] = useState<Record<string, unknown> | null>(null);
  const [reencryptPreview, setReencryptPreview] = useState<Record<string, unknown> | null>(null);
  const [busy, setBusy] = useState(false);

  const [newName, setNewName] = useState("");
  const [newEmail, setNewEmail] = useState("");
  const [newRole, setNewRole] = useState("VERIFICATION_OFFICER");
  const [newPassword, setNewPassword] = useState("");

  const loadAll = useCallback(async () => {
    const [usersRes, retRes, keysRes, rtRes] = await Promise.allSettled([
      apiRequest<UserListItem[]>("/api/v1/users"),
      apiRequest<RetentionStatusResponse>("/api/v1/retention/status"),
      apiRequest<KeyStatusResponse>("/api/v1/security/keys/status"),
      apiRequest<{
        database_dialect: string;
        rate_limiter: { status: string; configured_mode: string; redis_reachable: boolean | null; degraded_fallback_active: boolean };
        ocr_runtime: { pdf_native_extraction_ready: boolean; image_ocr_ready: boolean; tesseract_binary_found: boolean; easyocr_weights_present: boolean };
        advanced_verification: Record<string, string>;
      }>("/api/v1/settings/runtime-health"),
    ]);

    if (usersRes.status === "fulfilled") {
      setUsers(usersRes.value);
      setUsersError("");
    } else {
      setUsersError(getErrorMessage(usersRes.reason, "Failed to load user directory."));
    }

    if (retRes.status === "fulfilled") {
      setRetentionStatus(retRes.value);
      setRetentionError("");
    } else {
      setRetentionError(getErrorMessage(retRes.reason, "Failed to load retention status."));
    }

    if (keysRes.status === "fulfilled") {
      setKeyStatus(keysRes.value);
      setKeysError("");
    } else {
      setKeysError(getErrorMessage(keysRes.reason, "Failed to load key status."));
    }

    if (rtRes.status === "fulfilled") {
      setRuntimeHealth(rtRes.value);
    }
  }, []);

  useEffect(() => {
    let active = true;
    Promise.allSettled([
      apiRequest<UserListItem[]>("/api/v1/users"),
      apiRequest<RetentionStatusResponse>("/api/v1/retention/status"),
      apiRequest<KeyStatusResponse>("/api/v1/security/keys/status"),
      apiRequest<{
        database_dialect: string;
        rate_limiter: { status: string; configured_mode: string; redis_reachable: boolean | null; degraded_fallback_active: boolean };
        ocr_runtime: { pdf_native_extraction_ready: boolean; image_ocr_ready: boolean; tesseract_binary_found: boolean; easyocr_weights_present: boolean };
        advanced_verification: Record<string, string>;
      }>("/api/v1/settings/runtime-health"),
    ]).then(([usersRes, retRes, keysRes, rtRes]) => {
      if (!active) return;
      if (usersRes.status === "fulfilled") {
        setUsers(usersRes.value);
        setUsersError("");
      } else {
        setUsersError(getErrorMessage(usersRes.reason, "Failed to load user directory."));
      }
      if (retRes.status === "fulfilled") {
        setRetentionStatus(retRes.value);
        setRetentionError("");
      } else {
        setRetentionError(getErrorMessage(retRes.reason, "Failed to load retention status."));
      }
      if (keysRes.status === "fulfilled") {
        setKeyStatus(keysRes.value);
        setKeysError("");
      } else {
        setKeysError(getErrorMessage(keysRes.reason, "Failed to load key status."));
      }
      if (rtRes.status === "fulfilled") {
        setRuntimeHealth(rtRes.value);
      }
    });
    return () => {
      active = false;
    };
  }, []);

  const handleProvisionUser = async (e: React.FormEvent) => {
    e.preventDefault();
    setActionMsg("");
    setActionErr("");
    setBusy(true);
    try {
      await apiRequest("/api/v1/auth/register", {
        method: "POST",
        body: JSON.stringify({
          name: newName.trim(),
          email: newEmail.trim(),
          role: newRole,
          password: newPassword,
        }),
      });
      setNewName("");
      setNewEmail("");
      setNewPassword("");
      setActionMsg("New operator account provisioned and audited.");
      await loadAll();
    } catch (err: unknown) {
      setActionErr(getErrorMessage(err, "Failed to provision user account."));
    } finally {
      setBusy(false);
    }
  };

  const handleRoleChange = async (targetUser: UserListItem, role: string) => {
    setActionMsg("");
    setActionErr("");
    try {
      await apiRequest(`/api/v1/users/${targetUser.id}/role`, {
        method: "PATCH",
        body: JSON.stringify({ role }),
      });
      setActionMsg(`Updated role for ${targetUser.email} to ${role}.`);
      await loadAll();
    } catch (err: unknown) {
      setActionErr(getErrorMessage(err, "Failed to update user role."));
    }
  };

  const handleStatusToggle = async (targetUser: UserListItem) => {
    setActionMsg("");
    setActionErr("");
    try {
      await apiRequest(`/api/v1/users/${targetUser.id}/status`, {
        method: "PATCH",
        body: JSON.stringify({ is_active: !targetUser.is_active }),
      });
      setActionMsg(
        `${targetUser.email} ${targetUser.is_active ? "deactivated" : "reactivated"}.`
      );
      await loadAll();
    } catch (err: unknown) {
      setActionErr(getErrorMessage(err, "Failed to update user status."));
    }
  };

  const handleUnlockUser = async (targetUser: UserListItem) => {
    setActionMsg("");
    setActionErr("");
    try {
      await apiRequest(`/api/v1/users/${targetUser.id}/unlock`, { method: "POST" });
      setActionMsg(`Cleared lockout counter for ${targetUser.email}.`);
    } catch (err: unknown) {
      setActionErr(getErrorMessage(err, "Failed to unlock account."));
    }
  };

  const handleRetentionDryRun = async () => {
    setActionMsg("");
    setActionErr("");
    setBusy(true);
    try {
      const res = await apiRequest<Record<string, unknown>>("/api/v1/retention/purge", {
        method: "POST",
        body: JSON.stringify({ dry_run: true }),
      });
      setPurgePreview(res);
      setActionMsg("Retention dry-run completed (no records deleted).");
    } catch (err: unknown) {
      setActionErr(getErrorMessage(err, "Failed to run retention preview."));
    } finally {
      setBusy(false);
    }
  };

  const handleReencryptDryRun = async () => {
    setActionMsg("");
    setActionErr("");
    setBusy(true);
    try {
      const res = await apiRequest<Record<string, unknown>>("/api/v1/security/keys/reencrypt", {
        method: "POST",
        body: JSON.stringify({ dry_run: true, include_reports: true }),
      });
      setReencryptPreview(res);
      setActionMsg("Key rotation dry-run completed (no ciphertexts modified).");
    } catch (err: unknown) {
      setActionErr(getErrorMessage(err, "Failed to run key rotation dry-run."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6 font-mono text-xs">
      {actionMsg && (
        <div className="p-3 rounded-lg bg-[#07111F] border border-[#263B56] text-white flex items-center space-x-2">
          <Check className="w-4 h-4 shrink-0" />
          <span>{actionMsg}</span>
        </div>
      )}
      {actionErr && (
        <div className="p-3 rounded-lg bg-[#F87171]/15 border border-[#F87171]/40 text-red-200 flex items-center space-x-2">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{actionErr}</span>
        </div>
      )}

      {/* User Directory & Provisioning */}
      <div className="p-6 rounded-xl bg-[#0C1828] border border-[#1B2D45] space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center space-x-2 text-white font-bold uppercase">
            <Users className="w-4 h-4 text-[#CBD5E1]" />
            <span>OPERATOR &amp; RBAC MANAGEMENT</span>
          </div>
          <button
            type="button"
            onClick={() => void loadAll()}
            className="px-2.5 py-1 rounded bg-[#07111F] border border-[#263B56] text-[#CBD5E1] hover:text-[#F5F7FA] flex items-center space-x-1"
          >
            <RefreshCw className="w-3 h-3" />
            <span>REFRESH</span>
          </button>
        </div>

        {usersError ? (
          <div className="p-3 rounded bg-[#F87171]/15 border border-[#F87171]/40 text-red-200">
            {usersError}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[11px]">
              <thead>
                <tr className="border-b border-[#1B2D45] text-[#9AA9BA]">
                  <th className="pb-2 pr-3">OPERATOR</th>
                  <th className="pb-2 pr-3">ROLE</th>
                  <th className="pb-2 pr-3">MFA</th>
                  <th className="pb-2 pr-3">STATUS</th>
                  <th className="pb-2 text-right">ACTIONS</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1B2D45]">
                {users.map((u) => {
                  const isSelf = currentUser?.id === u.id;
                  return (
                    <tr key={u.id}>
                      <td className="py-2.5 pr-3">
                        <div className="text-white font-semibold">{u.name}</div>
                        <div className="text-[#9AA9BA]">{u.email}</div>
                      </td>
                      <td className="py-2.5 pr-3">
                        <select
                          aria-label={`Role for ${u.email}`}
                          value={u.role}
                          onChange={(e) => void handleRoleChange(u, e.target.value)}
                          className="bg-[#07111F] border border-[#1B2D45] rounded px-2 py-1 text-[#E2E8F0] outline-none"
                        >
                          {ROLE_OPTIONS.map((r) => (
                            <option key={r} value={r}>
                              {r}
                            </option>
                          ))}
                        </select>
                      </td>
                      <td className="py-2.5 pr-3 text-[#CBD5E1]">
                        {u.mfa_enabled ? "ENABLED" : "OFF"}
                      </td>
                      <td className="py-2.5 pr-3">
                        <span
                          className={`px-2 py-0.5 rounded border text-[10px] ${
                            u.is_active
                              ? "border-[#263B56] bg-[#07111F] text-white"
                              : "border-[#F87171]/40 bg-[#F87171]/15 text-red-200"
                          }`}
                        >
                          {u.is_active ? "ACTIVE" : "DISABLED"}
                        </span>
                      </td>
                      <td className="py-2.5 text-right whitespace-nowrap space-x-2">
                        <button
                          type="button"
                          onClick={() => void handleUnlockUser(u)}
                          className="px-2 py-1 rounded bg-[#07111F] hover:bg-[#1B2D45] border border-[#263B56] text-[#E2E8F0] inline-flex items-center space-x-1"
                          title="Reset failed login lockout"
                        >
                          <Unlock className="w-3 h-3" />
                          <span>UNLOCK</span>
                        </button>
                        <button
                          type="button"
                          disabled={isSelf && u.is_active}
                          onClick={() => void handleStatusToggle(u)}
                          className="px-2 py-1 rounded bg-[#07111F] hover:bg-[#1B2D45] border border-[#263B56] text-[#E2E8F0] disabled:opacity-40"
                        >
                          {u.is_active ? "DISABLE" : "ENABLE"}
                        </button>
                      </td>
                    </tr>
                  );
                })}
                {users.length === 0 && (
                  <tr>
                    <td colSpan={5} className="py-4 text-center text-[#9AA9BA]">
                      No operator accounts returned.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        )}

        <form
          onSubmit={handleProvisionUser}
          className="pt-4 border-t border-[#1B2D45] grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3"
        >
          <input
            type="text"
            required
            aria-label="New operator full name"
            placeholder="Full Name"
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            className="bg-[#07111F] border border-[#1B2D45] rounded-lg px-3 py-2 text-white outline-none"
          />
          <input
            type="email"
            required
            aria-label="New operator email"
            placeholder="operator@sentinel.gov.in"
            value={newEmail}
            onChange={(e) => setNewEmail(e.target.value)}
            className="bg-[#07111F] border border-[#1B2D45] rounded-lg px-3 py-2 text-white outline-none"
          />
          <select
            value={newRole}
            onChange={(e) => setNewRole(e.target.value)}
            aria-label="New user role"
            className="bg-[#07111F] border border-[#1B2D45] rounded-lg px-3 py-2 text-white outline-none"
          >
            {ROLE_OPTIONS.map((r) => (
              <option key={r} value={r}>
                {r}
              </option>
            ))}
          </select>
          <input
            type="password"
            required
            minLength={12}
            aria-label="New operator temporary password"
            placeholder="Strong Temp Password"
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
            className="bg-[#07111F] border border-[#1B2D45] rounded-lg px-3 py-2 text-white outline-none"
          />
          <div className="md:col-span-2 lg:col-span-4 flex justify-end">
            <button
              type="submit"
              disabled={busy}
              className="px-4 py-2 rounded-lg bg-[#D6B36A] hover:bg-[#F0D9A3] text-[#040812] font-bold uppercase flex items-center space-x-2 disabled:opacity-50"
            >
              <UserPlus className="w-3.5 h-3.5" />
              <span>PROVISION OPERATOR</span>
            </button>
          </div>
        </form>
      </div>

      {/* Retention Status & Key Rotation Status */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <div className="p-6 rounded-xl bg-[#0C1828] border border-[#1B2D45] space-y-3">
          <div className="flex items-center space-x-2 text-white font-bold uppercase">
            <Trash2 className="w-4 h-4 text-[#CBD5E1]" />
            <span>RETENTION &amp; LEGAL HOLD STATUS</span>
          </div>
          {retentionError ? (
            <div className="p-2.5 rounded bg-[#F87171]/15 border border-[#F87171]/40 text-red-200">
              {retentionError}
            </div>
          ) : retentionStatus ? (
            <div className="space-y-2 text-[11px] text-[#CBD5E1]">
              <div className="flex justify-between">
                <span className="text-[#9AA9BA]">EVIDENCE DOCS (ACTIVE / EXPIRED / HELD):</span>
                <span>
                  {retentionStatus.documents.active} / {retentionStatus.documents.expired_pending} /{" "}
                  {retentionStatus.documents.legal_hold}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#9AA9BA]">REPORTS (ACTIVE / EXPIRED / DELETED):</span>
                <span>
                  {retentionStatus.reports.active} / {retentionStatus.reports.expired_pending} /{" "}
                  {retentionStatus.reports.deleted}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#9AA9BA]">CASES UNDER LEGAL HOLD:</span>
                <span>{retentionStatus.cases_under_legal_hold}</span>
              </div>
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleRetentionDryRun()}
                className="mt-2 px-3 py-1.5 rounded bg-[#07111F] hover:bg-[#1B2D45] border border-[#263B56] text-white uppercase disabled:opacity-50"
              >
                PREVIEW EXPIRED PURGE (DRY RUN)
              </button>
              {purgePreview && (
                <pre className="mt-2 p-2.5 rounded bg-[#07111F] border border-[#1B2D45] text-[10px] text-[#CBD5E1] overflow-x-auto">
                  {JSON.stringify(purgePreview, null, 2)}
                </pre>
              )}
            </div>
          ) : (
            <div className="text-[#9AA9BA]">Loading retention metrics...</div>
          )}
        </div>

        <div className="p-6 rounded-xl bg-[#0C1828] border border-[#1B2D45] space-y-3">
          <div className="flex items-center space-x-2 text-white font-bold uppercase">
            <KeyRound className="w-4 h-4 text-[#CBD5E1]" />
            <span>ENCRYPTION KEY STATUS</span>
          </div>
          {keysError ? (
            <div className="p-2.5 rounded bg-[#F87171]/15 border border-[#F87171]/40 text-red-200">
              {keysError}
            </div>
          ) : keyStatus ? (
            <div className="space-y-2 text-[11px] text-[#CBD5E1]">
              <div className="flex justify-between">
                <span className="text-[#9AA9BA]">ACTIVE KEY ID:</span>
                <span className="text-white font-bold">{keyStatus.active_key_id}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#9AA9BA]">CONFIGURED KEY IDS:</span>
                <span>{keyStatus.configured_key_ids.join(", ") || "N/A"}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#9AA9BA]">PENDING RE-ENCRYPTION TOTAL:</span>
                <span>{keyStatus.pending_reencryption?.total ?? "N/A"}</span>
              </div>
              <div className="text-[10px] text-[#9AA9BA] flex items-center space-x-1 pt-1">
                <Shield className="w-3 h-3 shrink-0" />
                <span>Raw encryption key material is never returned by the API.</span>
              </div>
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleReencryptDryRun()}
                className="mt-2 px-3 py-1.5 rounded bg-[#07111F] hover:bg-[#1B2D45] border border-[#263B56] text-white uppercase disabled:opacity-50"
              >
                CHECK RE-ENCRYPTION (DRY RUN)
              </button>
              {reencryptPreview && (
                <pre className="mt-2 p-2.5 rounded bg-[#07111F] border border-[#1B2D45] text-[10px] text-[#CBD5E1] overflow-x-auto">
                  {JSON.stringify(reencryptPreview, null, 2)}
                </pre>
              )}
            </div>
          ) : (
            <div className="text-[#9AA9BA]">Loading encryption key status...</div>
          )}
        </div>
      </div>

      {/* Runtime Readiness Snapshot */}
      {runtimeHealth && (
        <div className="p-6 rounded-xl bg-[#0C1828] border border-[#1B2D45] space-y-3 text-[11px]">
          <div className="text-white font-bold uppercase">RUNTIME READINESS &amp; CAPABILITY STATUS</div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2 text-[#CBD5E1]">
            <div className="flex justify-between">
              <span className="text-[#9AA9BA]">DATABASE DIALECT:</span>
              <span className="text-white uppercase">{runtimeHealth.database_dialect}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-[#9AA9BA]">RATE LIMITER:</span>
              <span>
                {runtimeHealth.rate_limiter.configured_mode} ({runtimeHealth.rate_limiter.status})
                {runtimeHealth.rate_limiter.degraded_fallback_active ? " • FALLBACK" : ""}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-[#9AA9BA]">IMAGE OCR READY (TESSERACT / EASYOCR):</span>
              <span>
                {runtimeHealth.ocr_runtime.image_ocr_ready ? "YES" : "NO"} (tess=
                {runtimeHealth.ocr_runtime.tesseract_binary_found ? "yes" : "no"}, weights=
                {runtimeHealth.ocr_runtime.easyocr_weights_present ? "yes" : "no"})
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-[#9AA9BA]">PDF NATIVE EXTRACTION:</span>
              <span>{runtimeHealth.ocr_runtime.pdf_native_extraction_ready ? "READY" : "MISSING"}</span>
            </div>
          </div>
          <div className="pt-2 border-t border-[#1B2D45] flex flex-wrap gap-2 text-[10px]">
            {Object.entries(runtimeHealth.advanced_verification).map(([k, v]) => (
              <span key={k} className="px-2 py-0.5 rounded bg-[#07111F] border border-[#1B2D45] text-[#9AA9BA]">
                {k}: {v}
              </span>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
