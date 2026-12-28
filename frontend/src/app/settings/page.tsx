"use client";

import React, { useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import AdminOperationsPanel from "@/components/AdminOperationsPanel";
import { apiRequest, getErrorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { SystemSettingsData } from "@/lib/types";
import { Sliders, Database, Save, Check, Shield, Lock, Smartphone, AlertCircle } from "lucide-react";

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

  useEffect(() => {
    let active = true;
    apiRequest<{
      capabilities: Array<{ id: string; label: string; status: string; detail: string }>;
      disclaimer: string;
    }>("/api/v1/settings/capabilities")
      .then((res) => {
        if (!active) return;
        setCapabilities(Array.isArray(res.capabilities) ? res.capabilities : []);
        setCapabilitiesDisclaimer(res.disclaimer || "");
        setCapabilitiesError("");
      })
      .catch((err: unknown) => {
        if (!active) return;
        setCapabilitiesError(getErrorMessage(err, "Unable to load capability readiness status."));
      });
    return () => {
      active = false;
    };
  }, []);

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
    try {
      await apiRequest("/api/v1/auth/logout-all", { method: "POST" });
      await logout();
    } catch (err: unknown) {
      setErrorMsg(getErrorMessage(err, "Failed to revoke active sessions."));
    }
  };

  return (
    <AppShell>
      <div className="max-w-4xl mx-auto space-y-6">
        <div className="border-b border-[#24354F] pb-4">
          <div className="text-[11px] font-mono text-[#94A3B8] tracking-widest uppercase">
            ACCOUNT SECURITY &amp; HEURISTIC THRESHOLDS
          </div>
          <h1 className="text-2xl font-black text-white tracking-wide">Security & Platform Settings</h1>
        </div>

        {statusMsg && (
          <div className="p-3 rounded-lg bg-[#0F1A2C] border border-[#334B6E] text-white text-xs font-mono flex items-center space-x-2">
            <Check className="w-4 h-4 text-white shrink-0" />
            <span>{statusMsg}</span>
          </div>
        )}

        {errorMsg && (
          <div className="p-3 rounded-lg bg-[#0F1A2C] border border-[#334B6E] text-white text-xs font-mono flex items-center space-x-2">
            <AlertCircle className="w-4 h-4 text-white shrink-0" />
            <span>{errorMsg}</span>
          </div>
        )}

        <div className="grid grid-cols-1 md:grid-cols-2 gap-6 font-mono text-xs">
          <form onSubmit={handlePasswordChange} className="p-6 rounded-xl bg-[#172438] border border-[#24354F] space-y-4">
            <div className="flex items-center space-x-2 text-white font-bold uppercase">
              <Lock className="w-4 h-4 text-[#CBD5E1]" />
              <span>CHANGE SECURITY PASSWORD</span>
            </div>
            <div>
              <label htmlFor="settings-current-password" className="block text-[#94A3B8] uppercase mb-1">
                CURRENT PASSWORD
              </label>
              <input
                id="settings-current-password"
                type="password"
                required
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                className="w-full bg-[#0F1A2C] border border-[#24354F] focus:border-[#475569] rounded-lg p-2.5 text-white outline-none"
              />
            </div>
            <div>
              <label htmlFor="settings-new-password" className="block text-[#94A3B8] uppercase mb-1">
                NEW PASSWORD (MIN 12 CHARS)
              </label>
              <input
                id="settings-new-password"
                type="password"
                required
                minLength={12}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                className="w-full bg-[#0F1A2C] border border-[#24354F] focus:border-[#475569] rounded-lg p-2.5 text-white outline-none"
              />
            </div>
            <div className="flex items-center justify-between pt-1">
              <button
                type="button"
                onClick={handleLogoutAll}
                className="text-[11px] text-[#94A3B8] hover:text-[#F8FAFC] underline"
              >
                Revoke All Active Sessions
              </button>
              <button
                type="submit"
                className="px-4 py-2 rounded-lg bg-[#2563EB] hover:bg-[#1D4ED8] text-white font-bold uppercase transition"
              >
                UPDATE PASSWORD
              </button>
            </div>
          </form>

          <div className="p-6 rounded-xl bg-[#172438] border border-[#24354F] space-y-4">
            <div className="flex items-center justify-between text-white font-bold uppercase">
              <span className="flex items-center space-x-2">
                <Smartphone className="w-4 h-4 text-[#CBD5E1]" />
                <span>TOTP MFA (AAL2)</span>
              </span>
              <span className="text-[10px] px-2 py-0.5 rounded bg-[#0F1A2C] border border-[#334B6E]">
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
                  <div className="text-[10px] text-[#94A3B8] break-all text-center">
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
                    className="w-full bg-[#0F1A2C] border border-[#24354F] rounded-lg p-2.5 text-white outline-none text-center tracking-widest"
                  />
                  <button
                    type="submit"
                    className="w-full py-2 rounded-lg bg-[#2563EB] hover:bg-[#1D4ED8] text-white font-bold uppercase"
                  >
                    VERIFY & ACTIVATE MFA
                  </button>
                </form>
              ) : (
                <div className="space-y-3">
                  <p className="text-[#94A3B8] leading-relaxed">
                    Protect your operator account with RFC 6238 time-based one-time passwords (Google Authenticator, Authy, 1Password).
                  </p>
                  <button
                    onClick={startMfaSetup}
                    className="px-4 py-2 rounded-lg bg-[#2563EB] hover:bg-[#1D4ED8] text-white font-bold uppercase transition"
                  >
                    ENROLL AUTHENTICATOR APP
                  </button>
                </div>
              )
            ) : (
              <form onSubmit={handleDisableMfa} className="space-y-3">
                <p className="text-[#94A3B8]">MFA is active on this account. Confirm password and code to disable:</p>
                <input
                  type="password"
                  required
                  aria-label="Current password to disable MFA"
                  value={disablePassword}
                  onChange={(e) => setDisablePassword(e.target.value)}
                  placeholder="Current password"
                  className="w-full bg-[#0F1A2C] border border-[#24354F] rounded-lg p-2 text-white outline-none"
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
                  className="w-full bg-[#0F1A2C] border border-[#24354F] rounded-lg p-2 text-white outline-none"
                />
                <button
                  type="submit"
                  className="px-4 py-2 rounded-lg bg-[#0F1A2C] border border-[#334B6E] text-white font-bold uppercase"
                >
                  DISABLE MFA
                </button>
              </form>
            )}
          </div>
        </div>

        {isAdmin ? (
          <form onSubmit={handleSaveThresholds} className="space-y-6">
            <div className="p-6 rounded-xl bg-[#172438] border border-[#24354F] space-y-4 font-mono text-xs">
              <div className="flex items-center space-x-2 text-white font-bold uppercase">
                <Sliders className="w-4 h-4 text-[#CBD5E1]" />
                <span>HEURISTIC &amp; DIAGNOSTIC DETECTION THRESHOLDS (ADMINISTRATION)</span>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div>
                  <label htmlFor="settings-face-threshold" className="block text-[#94A3B8] uppercase mb-1">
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
                    className="w-full bg-[#0F1A2C] border border-[#24354F] focus:border-[#475569] rounded-lg p-2.5 text-white outline-none"
                  />
                  <p className="text-[10px] text-[#94A3B8] mt-1">
                    Applies to uncalibrated HOG/grayscale cosine similarity heuristic only; not calibrated biometric verification.
                  </p>
                </div>

                <div>
                  <label htmlFor="settings-ela-threshold" className="block text-[#94A3B8] uppercase mb-1">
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
                    className="w-full bg-[#0F1A2C] border border-[#24354F] focus:border-[#475569] rounded-lg p-2.5 text-white outline-none"
                  />
                  <p className="text-[10px] text-[#94A3B8] mt-1">
                    Uncalibrated JPEG recompression variance heuristic cutoff.
                  </p>
                </div>

                <div>
                  <label htmlFor="settings-noise-threshold" className="block text-[#94A3B8] uppercase mb-1">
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
                    className="w-full bg-[#0F1A2C] border border-[#24354F] focus:border-[#475569] rounded-lg p-2.5 text-white outline-none"
                  />
                  <p className="text-[10px] text-[#94A3B8] mt-1">
                    Diagnostic telemetry only — scoring weight 0.0 (excluded from Identity Trust Score).
                  </p>
                </div>

                <div>
                  <label htmlFor="settings-ocr-engine" className="block text-[#94A3B8] uppercase mb-1">
                    PREFERRED OCR ENGINE
                  </label>
                  <select
                    id="settings-ocr-engine"
                    value={ocrEngine}
                    onChange={(e) => setOcrEngine(e.target.value)}
                    className="w-full bg-[#0F1A2C] border border-[#24354F] focus:border-[#475569] rounded-lg p-2.5 text-white outline-none"
                  >
                    <option value="AUTO_SELECT">Auto-Detect & Fallback</option>
                    <option value="EASYOCR_DEEP_NEURAL">EasyOCR Deep Neural Reader</option>
                    <option value="TESSERACT_OCR">Tesseract OCR Engine</option>
                  </select>
                </div>
              </div>
            </div>

            <div className="p-6 rounded-xl bg-[#172438] border border-[#24354F] space-y-4 font-mono text-xs">
              <div className="flex items-center space-x-2 text-white font-bold uppercase">
                <Shield className="w-4 h-4 text-[#CBD5E1]" />
                <span>DOCUMENT &amp; REPORT RETENTION POLICY</span>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4 items-end">
                <div>
                  <label htmlFor="settings-evidence-retention" className="block text-[#94A3B8] uppercase mb-1">
                    EVIDENCE RETENTION (DAYS)
                  </label>
                  <input
                    id="settings-evidence-retention"
                    type="number"
                    min="1"
                    max="3650"
                    value={evidenceRetentionDays}
                    onChange={(e) => setEvidenceRetentionDays(e.target.value)}
                    className="w-full bg-[#0F1A2C] border border-[#24354F] focus:border-[#475569] rounded-lg p-2.5 text-white outline-none"
                  />
                </div>
                <div>
                  <label htmlFor="settings-report-retention" className="block text-[#94A3B8] uppercase mb-1">
                    REPORT RETENTION (DAYS)
                  </label>
                  <input
                    id="settings-report-retention"
                    type="number"
                    min="1"
                    max="3650"
                    value={reportRetentionDays}
                    onChange={(e) => setReportRetentionDays(e.target.value)}
                    className="w-full bg-[#0F1A2C] border border-[#24354F] focus:border-[#475569] rounded-lg p-2.5 text-white outline-none"
                  />
                </div>
                <label className="inline-flex items-center space-x-2 pb-2.5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={autoPurgeEnabled}
                    onChange={(e) => setAutoPurgeEnabled(e.target.checked)}
                    className="rounded border-[#334B6E] bg-[#0F1A2C] text-white"
                  />
                  <span className="text-[#CBD5E1]">Auto-purge expired records</span>
                </label>
              </div>
            </div>

            <div className="p-6 rounded-xl bg-[#172438] border border-[#24354F] space-y-4 font-mono text-xs">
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
                className="w-full bg-[#0F1A2C] border border-[#24354F] focus:border-[#475569] rounded-lg p-2.5 text-white outline-none"
              />
              <p className="text-[10px] text-[#94A3B8]">
                External blockchain anchoring is currently NOT IMPLEMENTED; entries are stored in the internal sequential SHA-256 / HMAC-SHA256 hash-chain ledger regardless of RPC URL configuration.
              </p>
            </div>

            <div className="flex justify-end">
              <button
                type="submit"
                className="px-6 py-2.5 rounded-lg bg-[#2563EB] hover:bg-[#1D4ED8] text-white font-mono font-bold text-xs tracking-wider uppercase transition flex items-center space-x-2"
              >
                <Save className="w-4 h-4" />
                <span>SAVE SYSTEM THRESHOLDS</span>
              </button>
            </div>
          </form>
        ) : (
          <div className="p-5 rounded-xl bg-[#172438] border border-[#24354F] text-xs font-mono text-[#94A3B8] flex items-center space-x-2">
            <Shield className="w-4 h-4 text-[#94A3B8]" />
            <span>Global forensic thresholds and RPC settings are managed exclusively by Administrators.</span>
          </div>
        )}
        {isAdmin && <AdminOperationsPanel />}

        {/* Phase D.4 Read-Only Capability Readiness Disclosures */}
        <section
          aria-label="Verification Capability Readiness"
          className="p-6 rounded-xl bg-[#172438] border border-[#24354F] space-y-4 font-mono text-xs"
        >
          <div className="flex items-center justify-between border-b border-[#24354F] pb-3">
            <div className="flex items-center space-x-2 text-white font-bold uppercase">
              <Shield className="w-4 h-4 text-[#06B6D4]" />
              <span>VERIFICATION CAPABILITY READINESS (READ-ONLY)</span>
            </div>
            <span className="text-[10px] text-[#94A3B8]">DETERMINED BY BACKEND</span>
          </div>

          {capabilitiesError ? (
            <div className="text-[#F87171]">{capabilitiesError}</div>
          ) : capabilities.length === 0 ? (
            <div className="text-[#94A3B8]">Loading capability statuses...</div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {capabilities.map((cap) => {
                const badgeClass =
                  cap.status === "CONFIGURED"
                    ? "bg-[#10B981]/15 text-[#34D399] border-[#10B981]/40"
                    : cap.status === "ERROR"
                    ? "bg-[#EF4444]/15 text-[#F87171] border-[#EF4444]/40"
                    : cap.status === "NOT_SUPPORTED"
                    ? "bg-[#F59E0B]/15 text-[#FBBF24] border-[#F59E0B]/40"
                    : "bg-[#64748B]/15 text-[#CBD5E1] border-[#64748B]/40";
                return (
                  <div
                    key={cap.id}
                    className="p-3.5 rounded-lg bg-[#111C2E] border border-[#24354F] space-y-1.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-[#F8FAFC] font-semibold">{cap.label}</span>
                      <span className={`px-2 py-0.5 rounded border text-[10px] font-bold ${badgeClass}`}>
                        {cap.status}
                      </span>
                    </div>
                    <p className="text-[11px] font-sans text-[#94A3B8]">{cap.detail}</p>
                  </div>
                );
              })}
            </div>
          )}

          {capabilitiesDisclaimer && (
            <p className="text-[10px] text-[#94A3B8] pt-1">{capabilitiesDisclaimer}</p>
          )}
        </section>
      </div>
    </AppShell>
  );
}
