"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import OtpVerificationCard from "@/components/OtpVerificationCard";
import { PendingLoginChallenge, loadPendingChallenge } from "@/lib/auth-challenge";

export default function VerifyLoginOtpPage() {
  const router = useRouter();
  const [challenge, setChallenge] = useState<PendingLoginChallenge | null>(null);
  const [checked, setChecked] = useState(false);

  useEffect(() => {
    let active = true;
    const existing = loadPendingChallenge();
    if (!existing) {
      router.replace("/login");
      return () => {
        active = false;
      };
    }
    Promise.resolve().then(() => {
      if (!active) return;
      setChallenge(existing);
      setChecked(true);
    });
    return () => {
      active = false;
    };
  }, [router]);

  if (!checked || !challenge) {
    return (
      <div className="min-h-screen bg-[#0B1220] text-[#94A3B8] flex items-center justify-center text-xs font-mono">
        <div className="flex flex-col items-center space-y-3">
          <div className="w-6 h-6 border-2 border-[#3B82F6] border-t-transparent rounded-full animate-spin" />
          <span>LOADING VERIFICATION SESSION...</span>
        </div>
      </div>
    );
  }

  return <OtpVerificationCard initialChallenge={challenge} />;
}
