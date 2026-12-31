export type RoomSliceUpdater<T> = T | ((prev: T) => T);

interface ForensicsSliceShape {
  mode: "methodology" | "case";
  caseId?: string | null;
}

function isForensicsSlice(value: unknown): value is ForensicsSliceShape {
  if (!value || typeof value !== "object") return false;
  const mode = (value as { mode?: unknown }).mode;
  return mode === "methodology" || mode === "case";
}

/**
 * Resolves a room-slice update safely inside a React functional state updater.
 * - Functional updaters receive the latest slice atomically (zero stale closures).
 * - Direct forensics updates shallow-merge only within the same case ID so unrelated
 *   async updates cannot wipe trustNodes/trustScoreLabel or layers, while switching
 *   cases or entering methodology mode starts cleanly without leaking stale data.
 */
export function mergeRoomSlice<T>(
  key: string,
  prevSlice: T,
  update: RoomSliceUpdater<T>
): T {
  if (typeof update === "function") {
    return (update as (prev: T) => T)(prevSlice);
  }

  if (update === undefined) {
    return prevSlice;
  }

  if (key === "forensics" && isForensicsSlice(update)) {
    if (update.mode === "methodology") {
      return update;
    }
    if (
      isForensicsSlice(prevSlice) &&
      prevSlice.mode === "case" &&
      Boolean(prevSlice.caseId) &&
      prevSlice.caseId === update.caseId
    ) {
      return { ...prevSlice, ...update };
    }
    return update;
  }

  if (prevSlice && typeof prevSlice === "object" && update && typeof update === "object") {
    return { ...prevSlice, ...update };
  }

  return update;
}
