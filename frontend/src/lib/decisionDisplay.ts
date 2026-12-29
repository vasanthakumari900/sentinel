import type { CaseDecisionItem, DecisionOutcome } from "./types";

export interface DecisionBadgeMeta {
  label: string;
  badgeStyle: string;
  panelBorder: string;
  summaryHint: string;
}

export function getDecisionBadgeMeta(decision?: DecisionOutcome | string | null): DecisionBadgeMeta {
  const norm = String(decision || "").toUpperCase();
  if (norm === "PASS") {
    return {
      label: "PASS",
      badgeStyle: "bg-[#22C55E]/15 text-[#34D399] border-[#22C55E]/40",
      panelBorder: "border-[#22C55E]/40",
      summaryHint:
        "Configured policy checks were satisfied with no unresolved contradictions. PASS does not guarantee absolute legal authenticity.",
    };
  }
  if (norm === "FAIL") {
    return {
      label: "FAIL",
      badgeStyle: "bg-[#F87171]/15 text-[#FCA5A5] border-[#F87171]/40",
      panelBorder: "border-[#F87171]/40",
      summaryHint:
        "Definitive authoritative or conclusive verification failure detected. Review the cited rule and evidence items before action.",
    };
  }
  return {
    label: "REVIEW",
    badgeStyle: "bg-[#FBBF24]/15 text-[#FCD34D] border-[#FBBF24]/40",
    panelBorder: "border-[#FBBF24]/40",
    summaryHint:
      "Evidence is incomplete, uncalibrated, unavailable, or requires reconciliation. Uncertain documents are routed to review rather than rejected.",
  };
}

export function getEvidenceResultBadge(result?: string | null): string {
  const norm = String(result || "").toUpperCase();
  if (norm === "VERIFIED") return "bg-[#22C55E]/15 text-[#34D399] border-[#22C55E]/40";
  if (norm === "FAILED") return "bg-[#F87171]/15 text-[#FCA5A5] border-[#F87171]/40";
  if (norm === "INCONCLUSIVE") return "bg-[#FBBF24]/15 text-[#FCD34D] border-[#FBBF24]/40";
  return "bg-[#101C2C] text-[#9AA9BA] border-[#344A63]";
}

export function canSubmitDecisionReview(
  role?: string | null,
  userId?: string | null,
  assignedTo?: string | null,
  createdBy?: string | null
): boolean {
  const normRole = String(role || "").toUpperCase();
  if (normRole === "ADMINISTRATOR") return true;
  if (normRole === "INVESTIGATOR" && userId && (userId === assignedTo || userId === createdBy)) {
    return true;
  }
  return false;
}

export function canOverrideDecision(role?: string | null): boolean {
  return String(role || "").toUpperCase() === "ADMINISTRATOR";
}

export function canConfirmPendingAdjudication(
  role?: string | null,
  userId?: string | null,
  proposerId?: string | null
): boolean {
  return (
    String(role || "").toUpperCase() === "ADMINISTRATOR" &&
    Boolean(userId) &&
    userId !== proposerId
  );
}

export function getDecisionOriginLabel(
  entry: Pick<CaseDecisionItem, "decision_type" | "human_generated" | "approval_status">
): string {
  const t = String(entry.decision_type || "").toUpperCase();
  if (t === "HUMAN_ADJUDICATION") {
    const st = String(entry.approval_status || "").toUpperCase();
    if (st === "PENDING_SECOND_REVIEW") return "HUMAN ADJUDICATION (PENDING 2ND REVIEW)";
    if (st === "REJECTED") return "HUMAN ADJUDICATION (REJECTED)";
    if (st === "APPROVED") return "HUMAN ADJUDICATION (DUAL-REVIEW APPROVED)";
    return "HUMAN ADJUDICATION";
  }
  if (t === "HUMAN_OVERRIDE") return "ADMIN OVERRIDE (HUMAN)";
  if (t === "HUMAN_REVIEW") return "HUMAN REVIEW";
  return entry.human_generated ? "HUMAN DECISION" : "AUTOMATED ENGINE";
}

export function formatDecisionTransition(
  entry: Pick<CaseDecisionItem, "decision_type" | "previous_decision" | "decision" | "approval_status">
): string {
  if (entry.decision_type === "HUMAN_ADJUDICATION") {
    if (entry.approval_status === "PENDING_SECOND_REVIEW") {
      return `Pending: ${entry.previous_decision || "REVIEW"} → ${entry.decision}`;
    }
    if (entry.approval_status === "REJECTED") {
      return `Rejected (${entry.decision})`;
    }
    return entry.previous_decision
      ? `${entry.previous_decision} → ${entry.decision}`
      : entry.decision;
  }
  if (entry.decision_type === "HUMAN_OVERRIDE" && entry.previous_decision) {
    return `${entry.previous_decision} → ${entry.decision}`;
  }
  if (entry.decision_type === "HUMAN_REVIEW") {
    return `Reviewed (${entry.decision})`;
  }
  if (entry.previous_decision && entry.previous_decision !== entry.decision) {
    return `${entry.previous_decision} → ${entry.decision}`;
  }
  return entry.decision;
}
