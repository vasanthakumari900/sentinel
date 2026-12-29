"use client";

import React, { useEffect } from "react";
import { useRouter } from "next/navigation";

export default function VerifyLoginOtpRedirectPage() {
  const router = useRouter();

  useEffect(() => {
    // OTP verification now renders inline on /login; redirect any legacy bookmark cleanly.
    router.replace("/login");
  }, [router]);

  return (
    <div className="min-h-screen bg-[#0A1422] text-[#9AA9BA] flex items-center justify-center text-xs font-mono">
      <div className="flex flex-col items-center space-y-3">
        <div className="w-6 h-6 border-2 border-[#D6B36A] border-t-transparent rounded-full animate-spin" />
        <span>REDIRECTING TO LOGIN...</span>
      </div>
    </div>
  );
}
