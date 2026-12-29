/** Client-side password strength feedback matching backend NIST/OWASP validation rules. */
export interface PasswordStrength {
  score: 0 | 1 | 2 | 3 | 4;
  label: "Too short" | "Weak" | "Fair" | "Strong" | "Very strong";
  barClass: string;
  checks: {
    length12: boolean;
    threeClassesOr16: boolean;
    within72Bytes: boolean;
  };
}

export function evaluatePasswordStrength(password: string): PasswordStrength {
  if (!password) {
    return {
      score: 0,
      label: "Too short",
      barClass: "bg-[#243449]",
      checks: { length12: false, threeClassesOr16: false, within72Bytes: true },
    };
  }
  const hasUpper = /[A-Z]/.test(password);
  const hasLower = /[a-z]/.test(password);
  const hasDigit = /\d/.test(password);
  const hasSymbol = /[^A-Za-z0-9]/.test(password);
  const classes = [hasUpper, hasLower, hasDigit, hasSymbol].filter(Boolean).length;
  const byteLen = new TextEncoder().encode(password).length;
  const length12 = password.length >= 12;
  const within72Bytes = byteLen <= 72;
  const threeClassesOr16 = password.length >= 16 || classes >= 3;

  if (!length12 || !within72Bytes) {
    return {
      score: 1,
      label: length12 ? "Weak" : "Too short",
      barClass: "bg-[#F87171]",
      checks: { length12, threeClassesOr16, within72Bytes },
    };
  }
  if (!threeClassesOr16) {
    return {
      score: 2,
      label: "Fair",
      barClass: "bg-[#FBBF24]",
      checks: { length12, threeClassesOr16, within72Bytes },
    };
  }
  if (password.length >= 16 && classes >= 3) {
    return {
      score: 4,
      label: "Very strong",
      barClass: "bg-[#22C55E]",
      checks: { length12, threeClassesOr16, within72Bytes },
    };
  }
  return {
    score: 3,
    label: "Strong",
    barClass: "bg-[#3B82F6]",
    checks: { length12, threeClassesOr16, within72Bytes },
  };
}
