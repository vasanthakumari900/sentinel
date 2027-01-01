import { DocumentItem } from "./types";

export interface FilenameSummary {
  primary: string;
  extraCount: number;
  count: number;
  fullTitle: string;
  isLegacyEmpty: boolean;
}

export function getActiveDocuments(docs?: DocumentItem[] | null): DocumentItem[] {
  if (!Array.isArray(docs)) return [];
  return docs.filter((d) => d && !d.is_deleted);
}

export function formatFilenameSummary(
  docs?: DocumentItem[] | null,
  emptyLabel = "No document attached"
): FilenameSummary {
  const active = getActiveDocuments(docs);
  const names = active
    .map((d) => (d.original_filename || "").trim())
    .filter((n) => n.length > 0);
  if (names.length === 0) {
    return {
      primary: active.length > 0 ? `${active.length} unnamed file(s)` : emptyLabel,
      extraCount: 0,
      count: active.length,
      fullTitle: active.length > 0 ? `${active.length} document(s) without recorded filename` : emptyLabel,
      isLegacyEmpty: active.length === 0,
    };
  }
  return {
    primary: names[0],
    extraCount: Math.max(0, names.length - 1),
    count: active.length,
    fullTitle: names.join(", "),
    isLegacyEmpty: false,
  };
}

export function formatCompactFileSize(bytes?: number | null): string {
  if (typeof bytes !== "number" || !Number.isFinite(bytes) || bytes < 0) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}
