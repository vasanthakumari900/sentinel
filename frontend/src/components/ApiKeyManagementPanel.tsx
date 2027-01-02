"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, getErrorMessage } from "@/lib/api";
import { formatLocalDateTime } from "@/lib/clientHelpers";
import { useAuth } from "@/lib/auth-context";
import type {
  ApiKeyCreatedResponse,
  ApiKeyItem,
  ApiKeyScopeInfo,
  ApiKeyScopesResponse,
} from "@/lib/types";
import { KeyRound, Plus, Copy, Check, RotateCw, Trash2, AlertTriangle, Shield } from "lucide-react";
import { Alert } from "@/components/ui/Alert";
import { Modal } from "@/components/ui/Modal";

const DEFAULT_EXPIRY_OPTIONS = [30, 90, 180, 365];

function statusBadgeClass(status: string): string {
  switch (status.toUpperCase()) {
    case "ACTIVE":
      return "bg-[#22C55E]/15 text-[#34D399] border-[#22C55E]/40";
    case "REVOKED":
      return "bg-[#F87171]/15 text-[#FCA5A5] border-[#F87171]/40";
    case "EXPIRED":
      return "bg-[#FBBF24]/15 text-[#FBBF24] border-[#FBBF24]/40";
    default:
      return "bg-[#64748B]/15 text-[#CBD5E1] border-[#64748B]/40";
  }
}

export default function ApiKeyManagementPanel() {
  const { isAdmin } = useAuth();
  const [keys, setKeys] = useState<ApiKeyItem[]>([]);
  const [scopes, setScopes] = useState<ApiKeyScopeInfo[]>([]);
  const [expiryOptions, setExpiryOptions] = useState<number[]>(DEFAULT_EXPIRY_OPTIONS);
  const [showAllAdmin, setShowAllAdmin] = useState(false);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState("");
  const [statusMsg, setStatusMsg] = useState("");

  // Form state
  const [name, setName] = useState("");
  const [selectedScopes, setSelectedScopes] = useState<string[]>(["analytics:read"]);
  const [expiresInDays, setExpiresInDays] = useState<number>(90);
  const [rateLimit, setRateLimit] = useState<string>("60");
  const [submitting, setSubmitting] = useState(false);

  // One-time secret reveal (in-memory React state only — never stored in web storage)
  const [createdKey, setCreatedKey] = useState<ApiKeyCreatedResponse | null>(null);
  const [copiedSecret, setCopiedSecret] = useState(false);

  // Confirmation modal state
  const [confirmAction, setConfirmAction] = useState<{
    type: "revoke" | "regenerate";
    key: ApiKeyItem;
  } | null>(null);
  const [actionBusy, setActionBusy] = useState(false);

  const loadData = useCallback(async (signal?: AbortSignal) => {
    setErrorMsg("");
    try {
      const [scopesRes, keysRes] = await Promise.all([
        apiRequest<ApiKeyScopesResponse>("/api/v1/api-keys/scopes", { cacheTtlMs: 30000, signal }),
        apiRequest<ApiKeyItem[]>(
          isAdmin && showAllAdmin ? "/api/v1/api-keys?all=true" : "/api/v1/api-keys",
          { signal }
        ),
      ]);
      setScopes(Array.isArray(scopesRes?.scopes) ? scopesRes.scopes : []);
      if (Array.isArray(scopesRes?.valid_expiry_days) && scopesRes.valid_expiry_days.length > 0) {
        setExpiryOptions(scopesRes.valid_expiry_days);
      }
      setKeys(Array.isArray(keysRes) ? keysRes : []);
    } catch (err: unknown) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      setErrorMsg(getErrorMessage(err, "Unable to load API keys."));
    } finally {
      setLoading(false);
    }
  }, [isAdmin, showAllAdmin]);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    Promise.all([
      apiRequest<ApiKeyScopesResponse>("/api/v1/api-keys/scopes", {
        cacheTtlMs: 30000,
        signal: controller.signal,
      }),
      apiRequest<ApiKeyItem[]>(
        isAdmin && showAllAdmin ? "/api/v1/api-keys?all=true" : "/api/v1/api-keys",
        { signal: controller.signal }
      ),
    ])
      .then(([scopesRes, keysRes]) => {
        if (!active) return;
        setErrorMsg("");
        setScopes(Array.isArray(scopesRes?.scopes) ? scopesRes.scopes : []);
        if (Array.isArray(scopesRes?.valid_expiry_days) && scopesRes.valid_expiry_days.length > 0) {
          setExpiryOptions(scopesRes.valid_expiry_days);
        }
        setKeys(Array.isArray(keysRes) ? keysRes : []);
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (active) setErrorMsg(getErrorMessage(err, "Unable to load API keys."));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [isAdmin, showAllAdmin]);

  const toggleScope = (scopeId: string, selectable: boolean) => {
    if (!selectable) return;
    setSelectedScopes((prev) =>
      prev.includes(scopeId) ? prev.filter((s) => s !== scopeId) : [...prev, scopeId]
    );
  };

  const handleGenerate = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg("");
    setStatusMsg("");
    const trimmed = name.trim();
    if (trimmed.length < 2) {
      setErrorMsg("Enter a descriptive key name (at least 2 characters).");
      return;
    }
    if (selectedScopes.length === 0) {
      setErrorMsg("Select at least one permission scope.");
      return;
    }
    const parsedRate = parseInt(rateLimit, 10);
    if (!Number.isFinite(parsedRate) || parsedRate < 1 || parsedRate > 600) {
      setErrorMsg("Rate limit must be between 1 and 600 requests per minute.");
      return;
    }
    setSubmitting(true);
    try {
      const res = await apiRequest<ApiKeyCreatedResponse>("/api/v1/api-keys", {
        method: "POST",
        body: JSON.stringify({
          name: trimmed,
          scopes: selectedScopes,
          expires_in_days: expiresInDays,
          rate_limit_per_minute: parsedRate,
        }),
      });
      setCreatedKey(res);
      setCopiedSecret(false);
      setName("");
      setStatusMsg(`API key "${res.name}" generated. Copy it now before dismissing.`);
      await loadData();
    } catch (err: unknown) {
      setErrorMsg(getErrorMessage(err, "Failed to generate API key."));
    } finally {
      setSubmitting(false);
    }
  };

  const handleCopyPlaintext = async () => {
    if (!createdKey?.plaintext_key) return;
    try {
      if (!navigator.clipboard?.writeText) throw new Error("Clipboard unavailable");
      await navigator.clipboard.writeText(createdKey.plaintext_key);
      setCopiedSecret(true);
      setTimeout(() => setCopiedSecret(false), 2500);
    } catch {
      setErrorMsg("Clipboard copy unavailable in this browser. Select and copy the key manually.");
    }
  };

  const executeConfirmAction = async () => {
    if (!confirmAction) return;
    setActionBusy(true);
    setErrorMsg("");
    setStatusMsg("");
    try {
      if (confirmAction.type === "revoke") {
        await apiRequest(`/api/v1/api-keys/${confirmAction.key.id}/revoke`, {
          method: "POST",
        });
        setStatusMsg(`Revoked API key "${confirmAction.key.name}" (${confirmAction.key.key_prefix}).`);
        if (createdKey?.id === confirmAction.key.id) {
          setCreatedKey(null);
        }
      } else {
        const regen = await apiRequest<ApiKeyCreatedResponse>(
          `/api/v1/api-keys/${confirmAction.key.id}/regenerate`,
          { method: "POST", body: JSON.stringify({}) }
        );
        setCreatedKey(regen);
        setCopiedSecret(false);
        setStatusMsg(`Regenerated "${regen.name}". Previous key was revoked immediately.`);
      }
      setConfirmAction(null);
      await loadData();
    } catch (err: unknown) {
      setErrorMsg(getErrorMessage(err, "API key action failed."));
    } finally {
      setActionBusy(false);
    }
  };

  return (
    <section
      id="settings-station-api-keys"
      aria-label="External Integration API Keys"
      className="p-6 rounded-xl bg-[#0C1828] border border-[#1B2D45] space-y-5 font-mono text-xs scroll-mt-20"
    >
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#1B2D45] pb-3">
        <div className="flex items-center space-x-2 text-white font-bold uppercase">
          <KeyRound className="w-4 h-4 text-[#D6B36A]" />
          <span>API KEY MANAGEMENT (INTEGRATIONS)</span>
        </div>
        <div className="flex items-center gap-2">
          {isAdmin && (
            <label className="inline-flex items-center gap-1.5 text-[10px] text-[#CBD5E1] cursor-pointer select-none">
              <input
                type="checkbox"
                checked={showAllAdmin}
                onChange={(e) => setShowAllAdmin(e.target.checked)}
                className="rounded border-[#263B56] bg-[#07111F]"
              />
              <span>All users</span>
            </label>
          )}
          <span className="text-[10px] px-2 py-0.5 rounded border border-[#22D3EE]/35 bg-[#22D3EE]/10 text-[#67E8F9]">
            HMAC-SHA256 HASHED
          </span>
        </div>
      </div>

      <p className="text-[11px] font-sans text-[#9AA9BA] leading-relaxed">
        Generate scoped API keys for future automated integrations using the{" "}
        <code className="text-[#E2E8F0] font-mono">X-API-Key</code> header. Keys are generated strictly on the backend, stored only as keyed HMAC-SHA256 digests, rate-limited per key, and never displayed again after creation. Foundation endpoint:{" "}
        <code className="text-[#67E8F9] font-mono">GET /api/v1/integrations/status</code> (requires{" "}
        <code className="text-[#F0D9A3] font-mono">analytics:read</code>).
      </p>

      {statusMsg && <Alert variant="success">{statusMsg}</Alert>}
      {errorMsg && <Alert variant="error">{errorMsg}</Alert>}

      {createdKey && (
        <div
          data-testid="api-key-plaintext-reveal"
          className="p-4 rounded-xl bg-[#1A1306]/90 border border-[#D6B36A]/60 space-y-3"
        >
          <div className="flex items-start gap-2.5 text-[#F0D9A3]">
            <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
            <div className="space-y-1">
              <div className="font-bold uppercase tracking-wide">
                One-Time Secret Reveal — {createdKey.name}
              </div>
              <p className="text-[11px] font-sans text-[#FDE68A]/90">{createdKey.warning}</p>
            </div>
          </div>
          <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2">
            <input
              type="text"
              readOnly
              aria-label="Newly generated plaintext API key"
              value={createdKey.plaintext_key}
              className="flex-1 bg-[#040812] border border-[#D6B36A]/45 rounded-lg px-3 py-2 text-[#F5F7FA] font-mono text-[11px] outline-none"
            />
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => void handleCopyPlaintext()}
                className="inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg bg-[#D6B36A] hover:bg-[#F0D9A3] text-[#040812] font-bold text-[11px] transition-colors"
              >
                {copiedSecret ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                <span>{copiedSecret ? "COPIED" : "COPY"}</span>
              </button>
              <button
                type="button"
                onClick={() => setCreatedKey(null)}
                className="px-3 py-2 rounded-lg bg-[#07111F] hover:bg-[#1B2D45] border border-[#263B56] text-[#CBD5E1] text-[11px]"
              >
                DISMISS
              </button>
            </div>
          </div>
        </div>
      )}

      <form onSubmit={handleGenerate} className="p-4 rounded-xl bg-[#07111F] border border-[#1B2D45] space-y-4">
        <div className="flex items-center gap-2 text-[#E2E8F0] font-bold uppercase text-[11px]">
          <Plus className="w-3.5 h-3.5 text-[#22D3EE]" />
          <span>Generate New API Key</span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 items-end">
          <div className="sm:col-span-1">
            <label htmlFor="api-key-name" className="block text-[10px] leading-tight text-[#9AA9BA] uppercase mb-1.5 whitespace-nowrap">
              Key Name
            </label>
            <input
              id="api-key-name"
              type="text"
              required
              minLength={2}
              maxLength={100}
              placeholder="e.g. SIEM Status Connector"
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="w-full h-9 bg-[#0C1828] border border-[#1B2D45] focus:border-[#D6B36A] rounded-lg px-2.5 text-white outline-none font-sans text-xs"
            />
          </div>
          <div>
            <label htmlFor="api-key-expiry" className="block text-[10px] leading-tight text-[#9AA9BA] uppercase mb-1.5 whitespace-nowrap">
              Expiration Window
            </label>
            <select
              id="api-key-expiry"
              value={expiresInDays}
              onChange={(e) => setExpiresInDays(Number(e.target.value))}
              className="w-full h-9 bg-[#0C1828] border border-[#1B2D45] focus:border-[#D6B36A] rounded-lg px-2.5 text-white outline-none text-xs"
            >
              {expiryOptions.map((days) => (
                <option key={days} value={days}>
                  {days} days
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="api-key-ratelimit" className="block text-[10px] leading-tight text-[#9AA9BA] uppercase mb-1.5 whitespace-nowrap">
              Rate Limit / min
            </label>
            <input
              id="api-key-ratelimit"
              type="number"
              min={1}
              max={600}
              required
              value={rateLimit}
              onChange={(e) => setRateLimit(e.target.value)}
              className="w-full h-9 bg-[#0C1828] border border-[#1B2D45] focus:border-[#D6B36A] rounded-lg px-2.5 text-white outline-none text-xs"
            />
          </div>
        </div>

        <div className="space-y-2">
          <div className="text-[10px] text-[#9AA9BA] uppercase">Permission Scopes</div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            {scopes.map((sc) => {
              const checked = selectedScopes.includes(sc.scope);
              return (
                <label
                  key={sc.scope}
                  className={`p-2.5 rounded-lg border flex items-start gap-2 transition-colors ${
                    !sc.selectable
                      ? "bg-[#040812]/60 border-[#1B2D45]/60 opacity-55 cursor-not-allowed"
                      : checked
                      ? "bg-[#0C1D33] border-[#22D3EE]/50 cursor-pointer"
                      : "bg-[#0C1828] border-[#1B2D45] hover:border-[#263B56] cursor-pointer"
                  }`}
                >
                  <input
                    type="checkbox"
                    disabled={!sc.selectable}
                    checked={checked}
                    onChange={() => toggleScope(sc.scope, sc.selectable)}
                    className="mt-0.5 rounded border-[#263B56] bg-[#040812]"
                  />
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-[#F5F7FA] font-semibold text-[11px]">{sc.scope}</span>
                      {sc.admin_only && (
                        <span className="text-[9px] px-1.5 py-0.2 rounded bg-[#D6B36A]/15 text-[#F0D9A3] border border-[#D6B36A]/35">
                          ADMIN
                        </span>
                      )}
                    </div>
                    <p className="text-[10px] font-sans text-[#9AA9BA] leading-snug mt-0.5">
                      {sc.description}
                    </p>
                  </div>
                </label>
              );
            })}
          </div>
        </div>

        <div className="flex justify-end">
          <button
            type="submit"
            disabled={submitting || selectedScopes.length === 0}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-[#D6B36A] hover:bg-[#F0D9A3] text-[#040812] font-bold uppercase text-[11px] transition-colors disabled:opacity-50"
          >
            <KeyRound className="w-3.5 h-3.5" />
            <span>{submitting ? "GENERATING..." : "GENERATE API KEY"}</span>
          </button>
        </div>
      </form>

      <div className="space-y-2.5">
        <div className="flex items-center justify-between text-[10px] text-[#9AA9BA] uppercase">
          <span>Issued Keys ({keys.length})</span>
          <span className="inline-flex items-center gap-1">
            <Shield className="w-3 h-3 text-[#55D6C2]" />
            <span>Masked prefixes only</span>
          </span>
        </div>

        {loading ? (
          <div className="p-4 rounded-lg bg-[#07111F] border border-[#1B2D45] text-[#9AA9BA]">
            Loading API keys...
          </div>
        ) : keys.length === 0 ? (
          <div className="p-4 rounded-lg bg-[#07111F] border border-[#1B2D45] text-[#9AA9BA] font-sans text-xs">
            No API keys issued yet. Create a scoped key above when preparing an automated integration.
          </div>
        ) : (
          <div className="space-y-2.5">
            {keys.map((k) => {
              const isActive = k.effective_status === "ACTIVE";
              return (
                <div
                  key={k.id}
                  data-testid={`api-key-row-${k.key_prefix}`}
                  className="p-3.5 rounded-lg bg-[#07111F] border border-[#1B2D45] space-y-2"
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0 space-y-0.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-[#F5F7FA] font-bold text-xs">{k.name}</span>
                        <span
                          className={`px-1.5 py-0.5 rounded border text-[9px] font-bold uppercase ${statusBadgeClass(
                            k.effective_status
                          )}`}
                        >
                          {k.effective_status}
                        </span>
                      </div>
                      <div className="text-[11px] text-[#67E8F9] break-all">{k.masked_key}</div>
                      {isAdmin && showAllAdmin && k.owner_email && (
                        <div className="text-[10px] text-[#9AA9BA]">Owner: {k.owner_email}</div>
                      )}
                    </div>
                    <div className="flex items-center gap-1.5 shrink-0">
                      {isActive && (
                        <button
                          type="button"
                          onClick={() => setConfirmAction({ type: "regenerate", key: k })}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-[#0C1828] hover:bg-[#1B2D45] border border-[#263B56] text-[#CBD5E1] text-[10px] transition-colors"
                        >
                          <RotateCw className="w-3 h-3" />
                          <span>Regenerate</span>
                        </button>
                      )}
                      {isActive && (
                        <button
                          type="button"
                          onClick={() => setConfirmAction({ type: "revoke", key: k })}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-[#F87171]/15 hover:bg-[#F87171]/25 border border-[#F87171]/40 text-[#FCA5A5] text-[10px] transition-colors"
                        >
                          <Trash2 className="w-3 h-3" />
                          <span>Revoke</span>
                        </button>
                      )}
                    </div>
                  </div>

                  <div className="flex flex-wrap gap-1.5">
                    {k.scopes.map((sc) => (
                      <span
                        key={sc}
                        className="px-1.5 py-0.5 rounded bg-[#0C1828] border border-[#1B2D45] text-[#CBD5E1] text-[9px]"
                      >
                        {sc}
                      </span>
                    ))}
                  </div>

                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-2 border-t border-[#1B2D45]/70 text-[10px] text-[#9AA9BA]">
                    <div>
                      <span className="block text-[#64748B]">CREATED</span>
                      <span className="text-[#CBD5E1]">{formatLocalDateTime(k.created_at)}</span>
                    </div>
                    <div>
                      <span className="block text-[#64748B]">EXPIRES</span>
                      <span className="text-[#CBD5E1]">{formatLocalDateTime(k.expires_at)}</span>
                    </div>
                    <div>
                      <span className="block text-[#64748B]">LAST USED</span>
                      <span className="text-[#CBD5E1]">
                        {k.last_used_at ? formatLocalDateTime(k.last_used_at) : "Never"}
                      </span>
                    </div>
                    <div>
                      <span className="block text-[#64748B]">USAGE / LIMIT</span>
                      <span className="text-[#CBD5E1] tabular-nums">
                        {k.usage_count} calls • {k.rate_limit_per_minute}/min
                      </span>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      <Modal
        open={Boolean(confirmAction)}
        onClose={() => {
          if (!actionBusy) setConfirmAction(null);
        }}
        title={
          confirmAction?.type === "regenerate"
            ? "Regenerate API key?"
            : "Revoke API key?"
        }
        description={
          confirmAction?.type === "regenerate"
            ? `Regenerating "${confirmAction.key.name}" immediately revokes ${confirmAction.key.key_prefix} and issues a new secret key shown only once.`
            : `Revoking "${confirmAction?.key.name}" (${confirmAction?.key.key_prefix}) immediately blocks all integrations using this key. This cannot be undone.`
        }
      >
        <div className="flex flex-wrap justify-end gap-2.5 pt-2">
          <button
            type="button"
            disabled={actionBusy}
            onClick={() => setConfirmAction(null)}
            className="px-4 py-2 rounded-lg bg-[#07111F] hover:bg-[#1B2D45] border border-[#263B56] text-[#F5F7FA] text-xs font-semibold transition-colors disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={actionBusy}
            onClick={() => void executeConfirmAction()}
            className={`px-4 py-2 rounded-lg border text-xs font-semibold transition-colors disabled:opacity-50 ${
              confirmAction?.type === "revoke"
                ? "bg-[#F87171]/20 hover:bg-[#F87171]/30 border-[#F87171]/50 text-[#FCA5A5]"
                : "bg-[#D6B36A] hover:bg-[#F0D9A3] border-[#D6B36A] text-[#040812]"
            }`}
          >
            {actionBusy
              ? "Processing..."
              : confirmAction?.type === "revoke"
              ? "Revoke Key"
              : "Regenerate Key"}
          </button>
        </div>
      </Modal>
    </section>
  );
}
