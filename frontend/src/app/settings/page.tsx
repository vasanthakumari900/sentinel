"use client";

import React, { useEffect, useMemo, useState } from "react";
import dynamic from "next/dynamic";
import AppShell from "@/components/AppShell";
import { useFacilityWorld } from "@/components/world/FacilityWorldContext";

const AdminOperationsPanel = dynamic(() => import("@/components/AdminOperationsPanel"), {
  ssr: false,
  loading: () => (
    <div className="p-5 rounded-xl bg-[#0C1828] border border-[#1B2D45] text-xs font-mono text-[#9AA9BA]">
      Loading administrator operations panel...
    </div>
  ),
});

const ApiKeyManagementPanel = dynamic(() => import("@/components/ApiKeyManagementPanel"), {
  ssr: false,
  loading: () => (
    <div className="p-5 rounded-xl bg-[#0C1828] border border-[#1B2D45] text-xs font-mono text-[#9AA9BA]">
      Loading API key management...
    </div>
  ),
});
import { SpatialWorkspaceLayout } from "@/components/world/SpatialWorkspaceLayout";
import { apiRequest, getErrorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { SystemSettingsData } from "@/lib/types";
import { Sliders, Database, Save, Shield, Lock, Smartphone, Eye, EyeOff, LogOut, Check, X } from "lucide-react";
import { Alert } from "@/components/ui/Alert";
import { Modal } from "@/components/ui/Modal";
import { evaluatePasswordStrength } from "@/lib/passwordStrength";

export default function SettingsPage() {
  const { user, isAdmin, refreshUser, logout } = useAuth();

  const [faceThreshold, setFaceThreshold] = useState("0.60");
  const [elaThreshold, setElaThreshold] = useState("18.0");
  const [noiseThreshold, setNoiseThreshold] = useState("22.0");
  const [blockchainRpc, setBlockchainRpc] = useState("");
  const [ocrEngine, setOcrEngine] = useState("AUTO_SELECT");
  const [evidenceRetentionDays, setEvidenceRetentionDays] = useState("90");
  const [reportRetentionDays, setReportRetentionDays] = useState("30");
  const [autoPurgeEnabled, setAutoPurgeEnabled] = useState(true);

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [showCurrentPassword, setShowCurrentPassword] = useState(false);
  const [showNewPassword, setShowNewPassword] = useState(false);
  const [showRevokeModal, setShowRevokeModal] = useState(false);
  const [revokingSessions, setRevokingSessions] = useState(false);
  const [mfaSetupData, setMfaSetupData] = useState<{ qr_data_url: string; manual_key: string } | null>(null);
  const [mfaCode, setMfaCode] = useState("");
  const [disablePassword, setDisablePassword] = useState("");
  const [disableCode, setDisableCode] = useState("");

  const [statusMsg, setStatusMsg] = useState("");
  const [errorMsg, setErrorMsg] = useState("");
  const [capabilities, setCapabilities] = useState<
    Array<{ id: string; label: string; status: string; detail: string }>
  >([]);
  const [capabilitiesDisclaimer, setCapabilitiesDisclaimer] = useState("");
  const [capabilitiesError, setCapabilitiesError] = useState("");

  const isCustomer = user?.role === "CUSTOMER";
  useEffect(() => {
    if (!user || isCustomer) return;
    const controller = new AbortController();
    let active = true;
    apiRequest<{
      capabilities: Array<{ id: string; label: string; status: string; detail: string }>;
      disclaimer: string;
    }>("/api/v1/settings/capabilities", { cacheTtlMs: 10000, signal: controller.signal })
      .then((res) => {
        if (!active) return;
        setCapabilities(Array.isArray(res.capabilities) ? res.capabilities : []);
        setCapabilitiesDisclaimer(res.disclaimer || "");
        setCapabilitiesError("");
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (!active) return;
        setCapabilitiesError(getErrorMessage(err, "Unable to load capability readiness status."));
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [user, isCustomer]);

  useEffect(() => {
    if (!isAdmin) return;
    apiRequest<SystemSettingsData>("/api/v1/settings")
      .then((cfg) => {
        setFaceThreshold(String(cfg.face_similarity_threshold));
        setElaThreshold(String(cfg.ela_anomaly_threshold));
        setNoiseThreshold(String(cfg.noise_anomaly_threshold));
        setOcrEngine(cfg.preferred_ocr_engine || "AUTO_SELECT");
        setBlockchainRpc(cfg.blockchain_rpc_url || "");
        if (cfg.evidence_retention_days !== undefined) {
          setEvidenceRetentionDays(String(cfg.evidence_retention_days));
        }
        if (cfg.report_retention_days !== undefined) {
          setReportRetentionDays(String(cfg.report_retention_days));
        }
        if (cfg.auto_purge_enabled !== undefined) {
          setAutoPurgeEnabled(Boolean(cfg.auto_purge_enabled));
        }
      })
      .catch((err: unknown) => {
        setErrorMsg(getErrorMessage(err, "Failed to load system settings."));
      });
  }, [isAdmin]);

  const handleSaveThresholds = async (e: React.FormEvent) => {
    e.preventDefault();
    setStatusMsg("");
    setErrorMsg("");
    try {
      await apiRequest("/api/v1/settings", {
        method: "PUT",
        body: JSON.stringify({
          face_similarity_threshold: parseFloat(faceThreshold),
          ela_anomaly_threshold: parseFloat(elaThreshold),
          noise_anomaly_threshold: parseFloat(noiseThreshold),
          preferred_ocr_engine: ocrEngine,
          blockchain_rpc_url: blockchainRpc,
          evidence_retention_days: parseInt(evidenceRetentionDays, 10),
          report_retention_days: parseInt(reportRetentionDays, 10),
          auto_purge_enabled: autoPurgeEnabled,
        }),
      });
      setStatusMsg("System thresholds and retention policy saved and audited.");
    } catch (err: unknown) {
      setErrorMsg(getErrorMessage(err, "Failed to save settings."));
    }
  };

  const handlePasswordChange = async (e: React.FormEvent) => {
    e.preventDefault();
    setStatusMsg("");
    setErrorMsg("");
    try {
      await apiRequest("/api/v1/auth/change-password", {
        method: "POST",
        body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
      });
      setCurrentPassword("");
      setNewPassword("");
      await refreshUser();
      setStatusMsg("Password updated. Previous sessions revoked.");
    } catch (err: unknown) {
      setErrorMsg(getErrorMessage(err, "Failed to update password."));
    }
  };

  const startMfaSetup = async () => {
    setStatusMsg("");
    setErrorMsg("");
    try {
      const data = await apiRequest<{ qr_data_url: string; manual_key: string }>("/api/v1/auth/mfa/setup", {
        method: "POST",
      });
      setMfaSetupData(data);
    } catch (err: unknown) {
      setErrorMsg(getErrorMessage(err, "Unable to initialize MFA setup."));
    }
  };

  const confirmMfaEnable = async (e: React.FormEvent) => {
    e.preventDefault();
    setStatusMsg("");
    setErrorMsg("");
    try {
      await apiRequest("/api/v1/auth/mfa/enable", {
        method: "POST",
        body: JSON.stringify({ code: mfaCode }),
      });
      setMfaSetupData(null);
      setMfaCode("");
      await refreshUser();
      setStatusMsg("AAL2 TOTP Multi-Factor Authentication enabled.");
    } catch (err: unknown) {
      setErrorMsg(getErrorMessage(err, "Invalid verification code."));
    }
  };

  const handleDisableMfa = async (e: React.FormEvent) => {
    e.preventDefault();
    setStatusMsg("");
    setErrorMsg("");
    try {
      await apiRequest("/api/v1/auth/mfa/disable", {
        method: "POST",
        body: JSON.stringify({ password: disablePassword, code: disableCode }),
      });
      setDisablePassword("");
      setDisableCode("");
      await refreshUser();
      setStatusMsg("MFA disabled for account.");
    } catch (err: unknown) {
      setErrorMsg(getErrorMessage(err, "Failed to disable MFA."));
    }
  };

  const handleLogoutAll = async () => {
    setStatusMsg("");
    setErrorMsg("");
    setRevokingSessions(true);
    try {
      await apiRequest("/api/v1/auth/logout-all", { method: "POST" });
      setShowRevokeModal(false);
      await logout();
    } catch (err: unknown) {
      setShowRevokeModal(false);
      setErrorMsg(getErrorMessage(err, "Failed to revoke active sessions."));
    } finally {
      setRevokingSessions(false);
    }
  };

  const newPasswordStrength = evaluatePasswordStrength(newPassword);
  const { setRoomSlice, registerSelectHandler, selectedItemId, setSelectedItemId } = useFacilityWorld();

  const settingsStations = useMemo(
    () => [
      { id: "auth", label: "Authentication", shortLabel: "AUTH", statusText: user ? "ACTIVE" : "ANON", ok: Boolean(user) },
      { id: "mfa", label: "TOTP MFA", shortLabel: "MFA", statusText: user?.mfa_enabled ? "ENROLLED" : "NOT SET", ok: Boolean(user?.mfa_enabled) },
      { id: "password", label: "Password Policy", shortLabel: "PASSWORD", statusText: "MIN 12B", ok: true },
      { id: "sessions", label: "Session Control", shortLabel: "SESSIONS", statusText: "ROTATING", ok: true },
      { id: "api-keys", label: "API Keys", shortLabel: "API KEYS", statusText: "HMAC-SHA256", ok: true },
      { id: "policy", label: "Thresholds & Policy", shortLabel: "POLICY", statusText: isAdmin ? "ADMIN" : "VIEW", ok: isAdmin },
      {
        id: "capabilities",
        label: "Runtime Capabilities",
        shortLabel: "RUNTIME",
        statusText: isCustomer ? "STAFF ONLY" : `${capabilities.length} PROBES`,
        ok: isCustomer ? false : capabilities.length > 0 && !capabilitiesError,
      },
    ],
    [user, isAdmin, isCustomer, capabilities.length, capabilitiesError]
  );

  useEffect(() => {
    setRoomSlice("settings", {
      mfaEnabled: Boolean(user?.mfa_enabled),
      stations: settingsStations,
    });
  }, [setRoomSlice, user?.mfa_enabled, settingsStations]);

  useEffect(() => {
    registerSelectHandler((id) => {
      if (settingsStations.some((s) => s.id === id)) {
        const el = document.getElementById(`settings-station-${id}`);
        el?.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    });
    return () => registerSelectHandler(null);
  }, [registerSelectHandler, settingsStations]);

  return (
    <AppShell>
      <SpatialWorkspaceLayout
        room="settings"
        hint="Click any of the 7 physical 3D Security Console Stations to jump directly to its controls"
      >
        <div className="space-y-4">
        <div className="space-y-1">
          <div className="text-[10px] font-mono text-[#F0D9A3] tracking-[0.16em] uppercase">
            Security Operations Core
          </div>
          <h1 className="font-display text-lg font-bold text-[#F5F7FA] tracking-tight">
            Security &amp; Platform Settings
          </h1>
          <p className="text-[11px] text-[#9AA9BA]">
            Credentials, TOTP MFA, session revocation, policies, and runtime posture.
          </p>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-1.5" role="tablist" aria-label="Security stations">
          {settingsStations.map((st) => (
            <button
              key={st.id}
              type="button"
              role="tab"
              aria-selected={selectedItemId === st.id}
              onClick={() => {
                setSelectedItemId(st.id);
                const target = document.getElementById(`settings-station-${st.id}`);
                target?.scrollIntoView({ behavior: "smooth", block: "start" });
              }}
              className={`px-2 py-1.5 rounded-lg border text-[10px] font-mono truncate transition-colors ${
                selectedItemId === st.id
                  ? "bg-[#0C1D33] border-[#F0D9A3]/60 text-white"
                  : "bg-[#07111F]/80 border-[#1B2D45] text-[#CBD5E1] hover:border-[#22D3EE]/45"
              }`}
            >
              {st.shortLabel}
            </button>
          ))}
        </div>

        {statusMsg && (
          <Alert variant="success">{statusMsg}</Alert>
        )}

        {errorMsg && (
          <Alert variant="error">{errorMsg}</Alert>
        )}

        <div id="settings-station-auth" className="rounded-lg bg-[#07111F]/75 border border-[#1B2D45] px-3 py-2 flex items-center justify-between text-[10px] font-mono">
          <span className="text-[#9AA9BA]">CORE POSTURE • {user?.email || "AUTHENTICATED"}</span>
          <span className={user?.mfa_enabled ? "text-[#86EFAC] font-bold" : "text-[#F0D9A3] font-bold"}>
            {user?.mfa_enabled ? "MFA ON" : "MFA OFF"}
          </span>
        </div>

        <div id="settings-station-password" className="grid grid-cols-1 gap-4 font-mono text-xs">
          <form onSubmit={handlePasswordChange} className="p-6 rounded-xl bg-[#0C1828] border border-[#1B2D45] space-y-4">
            <div className="flex items-center space-x-2 text-white font-bold uppercase">
              <Lock className="w-4 h-4 text-[#D6B36A]" />
              <span>CHANGE SECURITY PASSWORD</span>
            </div>
            <div>
              <label htmlFor="settings-current-password" className="block text-[#9AA9BA] uppercase mb-1">
                CURRENT PASSWORD
              </label>
              <div className="relative">
                <input
                  id="settings-current-password"
                  type={showCurrentPassword ? "text" : "password"}
                  required
                  value={currentPassword}
                  onChange={(e) => setCurrentPassword(e.target.value)}
                  className="w-full bg-[#07111F] border border-[#1B2D45] focus:border-[#D6B36A] rounded-lg p-2.5 pr-10 text-white outline-none transition-colors"
                />
                <button
                  type="button"
                  onClick={() => setShowCurrentPassword((v) => !v)}
                  aria-label={showCurrentPassword ? "Hide current password" : "Show current password"}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[#9AA9BA] hover:text-[#F5F7FA] p-1 transition-colors"
                >
                  {showCurrentPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </div>
            <div>
              <label htmlFor="settings-new-password" className="block text-[#9AA9BA] uppercase mb-1">
                NEW PASSWORD (MIN 12 CHARS)
              </label>
              <div className="relative">
                <input
                  id="settings-new-password"
                  type={showNewPassword ? "text" : "password"}
                  required
                  minLength={12}
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  className="w-full bg-[#07111F] border border-[#1B2D45] focus:border-[#D6B36A] rounded-lg p-2.5 pr-10 text-white outline-none transition-colors"
                />
                <button
                  type="button"
                  onClick={() => setShowNewPassword((v) => !v)}
                  aria-label={showNewPassword ? "Hide new password" : "Show new password"}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[#9AA9BA] hover:text-[#F5F7FA] p-1 transition-colors"
                >
                  {showNewPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
              {newPassword.length > 0 && (
                <div className="mt-2.5 space-y-1.5 font-sans">
                  <div className="flex items-center justify-between text-[11px]">
                    <span className="text-[#9AA9BA]">Strength</span>
                    <span className="text-[#F5F7FA] font-medium">{newPasswordStrength.label}</span>
                  </div>
                  <div className="grid grid-cols-4 gap-1">
                    {[1, 2, 3, 4].map((seg) => (
                      <div
                        key={seg}
                        className={`h-1 rounded-full transition-colors ${
                          newPasswordStrength.score >= seg ? newPasswordStrength.barClass : "bg-[#07111F]"
                        }`}
                      />
                    ))}
                  </div>
                  <ul className="space-y-0.5 text-[11px] pt-0.5">
                    {[
                      { ok: newPasswordStrength.checks.length12, label: "At least 12 characters" },
                      { ok: newPasswordStrength.checks.threeClassesOr16, label: "3+ character types or 16+ chars" },
                      { ok: newPasswordStrength.checks.within72Bytes, label: "Maximum 72 bytes" },
                    ].map((item) => (
                      <li
                        key={item.label}
                        className={`flex items-center gap-1.5 ${item.ok ? "text-[#34D399]" : "text-[#9AA9BA]"}`}
                      >
                        {item.ok ? <Check className="w-3 h-3 shrink-0" /> : <X className="w-3 h-3 shrink-0" />}
                        <span>{item.label}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
            <div id="settings-station-sessions" className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[#1B2D45]">
              <button
                type="button"
                onClick={() => setShowRevokeModal(true)}
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-[#F87171]/15 hover:bg-[#F87171]/25 border border-[#F87171]/40 text-[#F87171] text-[11px] font-semibold transition-colors"
              >
                <LogOut className="w-3.5 h-3.5" />
                <span>Revoke All Sessions</span>
              </button>
              <button
                type="submit"
                className="px-4 py-2 rounded-lg bg-[#D6B36A] hover:bg-[#F0D9A3] text-[#040812] font-bold uppercase transition"
              >
                UPDATE PASSWORD
              </button>
            </div>
          </form>

          <div id="settings-station-mfa" className="p-6 rounded-xl bg-[#0C1828] border border-[#1B2D45] space-y-4">
            <div className="flex items-center justify-between text-white font-bold uppercase gap-2">
              <span className="flex items-center space-x-2">
                <Smartphone className="w-4 h-4 text-[#D6B36A]" />
                <span>TOTP MFA (AAL2)</span>
              </span>
              <span
                className={`text-[10px] px-2 py-0.5 rounded border font-bold ${
                  user?.mfa_enabled
                    ? "bg-[#22C55E]/15 text-[#34D399] border-[#22C55E]/40"
                    : "bg-[#FBBF24]/15 text-[#FBBF24] border-[#FBBF24]/40"
                }`}
              >
                {user?.mfa_enabled ? "ENABLED" : "NOT ENROLLED"}
              </span>
            </div>

            {!user?.mfa_enabled ? (
              mfaSetupData ? (
                <form onSubmit={confirmMfaEnable} className="space-y-3">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img
                    src={mfaSetupData.qr_data_url}
                    alt="TOTP QR Code"
                    className="w-36 h-36 bg-white p-1.5 rounded mx-auto"
                  />
                  <div className="text-[10px] text-[#9AA9BA] break-all text-center">
                    Manual Key: <span className="text-[#E2E8F0]">{mfaSetupData.manual_key}</span>
                  </div>
                  <input
                    type="text"
                    inputMode="numeric"
                    maxLength={6}
                    required
                    aria-label="6-digit authenticator verification code"
                    value={mfaCode}
                    onChange={(e) => setMfaCode(e.target.value)}
                    placeholder="Enter 6-digit code"
                    className="w-full bg-[#07111F] border border-[#1B2D45] rounded-lg p-2.5 text-white outline-none text-center tracking-widest"
                  />
                  <button
                    type="submit"
                    className="w-full py-2 rounded-lg bg-[#D6B36A] hover:bg-[#F0D9A3] text-[#040812] font-bold uppercase"
                  >
                    VERIFY & ACTIVATE MFA
                  </button>
                </form>
              ) : (
                <div className="space-y-3">
                  <p className="text-[#9AA9BA] leading-relaxed">
                    Protect your operator account with RFC 6238 time-based one-time passwords (Google Authenticator, Authy, 1Password).
                  </p>
                  <button
                    onClick={startMfaSetup}
                    className="px-4 py-2 rounded-lg bg-[#D6B36A] hover:bg-[#F0D9A3] text-[#040812] font-bold uppercase transition"
                  >
                    ENROLL AUTHENTICATOR APP
                  </button>
                </div>
              )
            ) : (
              <form onSubmit={handleDisableMfa} className="space-y-3">
                <p className="text-[#9AA9BA]">MFA is active on this account. Confirm password and code to disable:</p>
                <input
                  type="password"
                  required
                  aria-label="Current password to disable MFA"
                  value={disablePassword}
                  onChange={(e) => setDisablePassword(e.target.value)}
                  placeholder="Current password"
                  className="w-full bg-[#07111F] border border-[#1B2D45] rounded-lg p-2 text-white outline-none"
                />
                <input
                  type="text"
                  inputMode="numeric"
                  maxLength={6}
                  required
                  aria-label="6-digit TOTP code to disable MFA"
                  value={disableCode}
                  onChange={(e) => setDisableCode(e.target.value)}
                  placeholder="6-digit TOTP code"
                  className="w-full bg-[#07111F] border border-[#1B2D45] rounded-lg p-2 text-white outline-none"
                />
                <button
                  type="submit"
                  className="px-4 py-2 rounded-lg bg-[#07111F] border border-[#263B56] text-white font-bold uppercase"
                >
                  DISABLE MFA
                </button>
              </form>
            )}
          </div>
        </div>

        <ApiKeyManagementPanel />

        <div id="settings-station-policy">
        {isAdmin ? (
          <form onSubmit={handleSaveThresholds} className="space-y-6">
            <div className="p-6 rounded-xl bg-[#0C1828] border border-[#1B2D45] space-y-4 font-mono text-xs">
              <div className="flex items-center space-x-2 text-white font-bold uppercase">
                <Sliders className="w-4 h-4 text-[#CBD5E1]" />
                <span>HEURISTIC &amp; DIAGNOSTIC DETECTION THRESHOLDS (ADMINISTRATION)</span>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div>
                  <label htmlFor="settings-face-threshold" className="block text-[#9AA9BA] uppercase mb-1">
                    UNCALIBRATED HOG FACE SIMILARITY CUTOFF
                  </label>
                  <input
                    id="settings-face-threshold"
                    type="number"
                    step="0.01"
                    min="0.30"
                    max="0.95"
                    value={faceThreshold}
                    onChange={(e) => setFaceThreshold(e.target.value)}
                    className="w-full bg-[#07111F] border border-[#1B2D45] focus:border-[#475569] rounded-lg p-2.5 text-white outline-none"
                  />
                  <p className="text-[10px] text-[#9AA9BA] mt-1">
                    Applies to uncalibrated HOG/grayscale cosine similarity heuristic only; not calibrated biometric verification.
                  </p>
                </div>

                <div>
                  <label htmlFor="settings-ela-threshold" className="block text-[#9AA9BA] uppercase mb-1">
                    ELA ANOMALY CUTOFF
                  </label>
                  <input
                    id="settings-ela-threshold"
                    type="number"
                    step="0.5"
                    min="5"
                    max="60"
                    value={elaThreshold}
                    onChange={(e) => setElaThreshold(e.target.value)}
                    className="w-full bg-[#07111F] border border-[#1B2D45] focus:border-[#475569] rounded-lg p-2.5 text-white outline-none"
                  />
                  <p className="text-[10px] text-[#9AA9BA] mt-1">
                    Uncalibrated JPEG recompression variance heuristic cutoff.
                  </p>
                </div>

                <div>
                  <label htmlFor="settings-noise-threshold" className="block text-[#9AA9BA] uppercase mb-1">
                    GRID NOISE DISPARITY CUTOFF (DIAGNOSTIC ONLY)
                  </label>
                  <input
                    id="settings-noise-threshold"
                    type="number"
                    step="0.5"
                    min="2"
                    max="60"
                    value={noiseThreshold}
                    onChange={(e) => setNoiseThreshold(e.target.value)}
                    className="w-full bg-[#07111F] border border-[#1B2D45] focus:border-[#475569] rounded-lg p-2.5 text-white outline-none"
                  />
                  <p className="text-[10px] text-[#9AA9BA] mt-1">
                    Diagnostic telemetry only — scoring weight 0.0 (excluded from Identity Trust Score).
                  </p>
                </div>

                <div>
                  <label htmlFor="settings-ocr-engine" className="block text-[#9AA9BA] uppercase mb-1">
                    PREFERRED OCR ENGINE
                  </label>
                  <select
                    id="settings-ocr-engine"
                    value={ocrEngine}
                    onChange={(e) => setOcrEngine(e.target.value)}
                    className="w-full bg-[#07111F] border border-[#1B2D45] focus:border-[#475569] rounded-lg p-2.5 text-white outline-none"
                  >
                    <option value="AUTO_SELECT">Auto-Detect & Fallback</option>
                    <option value="EASYOCR_DEEP_NEURAL">EasyOCR Deep Neural Reader</option>
                    <option value="TESSERACT_OCR">Tesseract OCR Engine</option>
                  </select>
                </div>
              </div>
            </div>

            <div className="p-6 rounded-xl bg-[#0C1828] border border-[#1B2D45] space-y-4 font-mono text-xs">
              <div className="flex items-center space-x-2 text-white font-bold uppercase">
                <Shield className="w-4 h-4 text-[#CBD5E1]" />
                <span>DOCUMENT &amp; REPORT RETENTION POLICY</span>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4 items-end">
                <div>
                  <label htmlFor="settings-evidence-retention" className="block text-[#9AA9BA] uppercase mb-1">
                    EVIDENCE RETENTION (DAYS)
                  </label>
                  <input
                    id="settings-evidence-retention"
                    type="number"
                    min="1"
                    max="3650"
                    value={evidenceRetentionDays}
                    onChange={(e) => setEvidenceRetentionDays(e.target.value)}
                    className="w-full bg-[#07111F] border border-[#1B2D45] focus:border-[#475569] rounded-lg p-2.5 text-white outline-none"
                  />
                </div>
                <div>
                  <label htmlFor="settings-report-retention" className="block text-[#9AA9BA] uppercase mb-1">
                    REPORT RETENTION (DAYS)
                  </label>
                  <input
                    id="settings-report-retention"
                    type="number"
                    min="1"
                    max="3650"
                    value={reportRetentionDays}
                    onChange={(e) => setReportRetentionDays(e.target.value)}
                    className="w-full bg-[#07111F] border border-[#1B2D45] focus:border-[#475569] rounded-lg p-2.5 text-white outline-none"
                  />
                </div>
                <label className="inline-flex items-center space-x-2 pb-2.5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={autoPurgeEnabled}
                    onChange={(e) => setAutoPurgeEnabled(e.target.checked)}
                    className="rounded border-[#263B56] bg-[#07111F] text-white"
                  />
                  <span className="text-[#CBD5E1]">Auto-purge expired records</span>
                </label>
              </div>
            </div>

            <div className="p-6 rounded-xl bg-[#0C1828] border border-[#1B2D45] space-y-4 font-mono text-xs">
              <div className="flex items-center space-x-2 text-white font-bold uppercase">
                <Database className="w-4 h-4 text-[#CBD5E1]" />
                <span>INTEGRITY LEDGER RPC ENDPOINT (OPTIONAL)</span>
              </div>
              <input
                type="text"
                aria-label="Integrity ledger RPC endpoint (optional)"
                value={blockchainRpc}
                onChange={(e) => setBlockchainRpc(e.target.value)}
                placeholder="Leave blank for internal sequential SHA-256 hash-chain ledger"
                className="w-full bg-[#07111F] border border-[#1B2D45] focus:border-[#475569] rounded-lg p-2.5 text-white outline-none"
              />
              <p className="text-[10px] text-[#9AA9BA]">
                External blockchain anchoring is currently NOT IMPLEMENTED; entries are stored in the internal sequential SHA-256 / HMAC-SHA256 hash-chain ledger regardless of RPC URL configuration.
              </p>
            </div>

            <div className="flex justify-end">
              <button
                type="submit"
                className="px-6 py-2.5 rounded-lg bg-[#D6B36A] hover:bg-[#F0D9A3] text-[#040812] font-mono font-bold text-xs tracking-wider uppercase transition flex items-center space-x-2"
              >
                <Save className="w-4 h-4" />
                <span>SAVE SYSTEM THRESHOLDS</span>
              </button>
            </div>
          </form>
        ) : (
          <div className="p-5 rounded-xl bg-[#0C1828] border border-[#1B2D45] text-xs font-mono text-[#9AA9BA] flex items-center space-x-2">
            <Shield className="w-4 h-4 text-[#9AA9BA]" />
            <span>Global forensic thresholds and RPC settings are managed exclusively by Administrators.</span>
          </div>
        )}
        </div>
        {isAdmin && <AdminOperationsPanel />}

        {/* Phase D.4 Read-Only Capability Readiness Disclosures */}
        <section
          id="settings-station-capabilities"
          aria-label="Verification Capability Readiness"
          className="p-6 rounded-xl bg-[#0C1828] border border-[#1B2D45] space-y-4 font-mono text-xs"
        >
          <div className="flex items-center justify-between border-b border-[#1B2D45] pb-3">
            <div className="flex items-center space-x-2 text-white font-bold uppercase">
              <Shield className="w-4 h-4 text-[#55D6C2]" />
              <span>VERIFICATION CAPABILITY READINESS (READ-ONLY)</span>
            </div>
            <span className="text-[10px] text-[#9AA9BA]">DETERMINED BY BACKEND</span>
          </div>

          {isCustomer ? (
            <div className="text-[#9AA9BA]">
              Detailed backend runtime capability probes are restricted to staff roles. Contact an administrator for platform readiness status.
            </div>
          ) : capabilitiesError ? (
            <div className="text-[#F87171]">{capabilitiesError}</div>
          ) : capabilities.length === 0 ? (
            <div className="text-[#9AA9BA]">Loading capability statuses...</div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {capabilities.map((cap) => {
                const badgeClass =
                  cap.status === "CONFIGURED"
                    ? "bg-[#22C55E]/15 text-[#34D399] border-[#22C55E]/40"
                    : cap.status === "ERROR"
                    ? "bg-[#F87171]/15 text-[#F87171] border-[#F87171]/40"
                    : cap.status === "NOT_SUPPORTED"
                    ? "bg-[#FBBF24]/15 text-[#FBBF24] border-[#FBBF24]/40"
                    : "bg-[#64748B]/15 text-[#CBD5E1] border-[#64748B]/40";
                return (
                  <div
                    key={cap.id}
                    className="p-3.5 rounded-lg bg-[#07111F] border border-[#1B2D45] space-y-1.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-[#F5F7FA] font-semibold">{cap.label}</span>
                      <span className={`px-2 py-0.5 rounded border text-[10px] font-bold ${badgeClass}`}>
                        {cap.status}
                      </span>
                    </div>
                    <p className="text-[11px] font-sans text-[#9AA9BA]">{cap.detail}</p>
                  </div>
                );
              })}
            </div>
          )}

          {capabilitiesDisclaimer && (
            <p className="text-[10px] text-[#9AA9BA] pt-1">{capabilitiesDisclaimer}</p>
          )}
        </section>
        </div>
      </SpatialWorkspaceLayout>

      <Modal
        open={showRevokeModal}
        onClose={() => {
          if (!revokingSessions) setShowRevokeModal(false);
        }}
        title="Revoke all active sessions?"
        description="Every signed-in browser and device — including this current session — will be signed out immediately. You will need to sign in again with your password and OTP."
      >
        <div className="flex flex-wrap justify-end gap-2.5 pt-2">
          <button
            type="button"
            disabled={revokingSessions}
            onClick={() => setShowRevokeModal(false)}
            className="px-4 py-2 rounded-lg bg-[#07111F] hover:bg-[#1B2D45] border border-[#263B56] text-[#F5F7FA] text-xs font-semibold transition-colors disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={revokingSessions}
            onClick={() => void handleLogoutAll()}
            className="px-4 py-2 rounded-lg bg-[#F87171]/20 hover:bg-[#F87171]/30 border border-[#F87171]/50 text-[#F87171] text-xs font-semibold transition-colors disabled:opacity-50"
          >
            {revokingSessions ? "Revoking..." : "Revoke All & Sign Out"}
          </button>
        </div>
      </Modal>
    </AppShell>
  );
}
