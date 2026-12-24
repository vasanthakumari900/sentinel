"use client";

import React, { useState, useEffect } from "react";
import { useAuth } from "@/lib/auth-context";
import { Activity, Cpu, Menu } from "lucide-react";

interface NavbarProps {
  onOpenMobileMenu?: () => void;
}

export default function Navbar({ onOpenMobileMenu }: NavbarProps) {
  const { user } = useAuth();
  const [timeStr, setTimeStr] = useState("");

  useEffect(() => {
    const updateTime = () => {
      const now = new Date();
      setTimeStr(
        now.toLocaleString(undefined, {
          day: "2-digit",
          month: "short",
          year: "numeric",
          hour: "2-digit",
          minute: "2-digit",
          second: "2-digit",
          timeZoneName: "short",
        })
      );
    };
    updateTime();
    const timer = setInterval(updateTime, 1000);
    return () => clearInterval(timer);
  }, []);

  return (
    <header className="h-14 bg-[#111C2E]/95 backdrop-blur border-b border-[#24354F] px-4 sm:px-6 flex items-center justify-between shrink-0">
      <div className="flex items-center space-x-3 sm:space-x-4 min-w-0">
        {onOpenMobileMenu && (
          <button
            type="button"
            onClick={onOpenMobileMenu}
            aria-label="Open navigation menu"
            className="lg:hidden p-1.5 rounded-md bg-[#172438] border border-[#24354F] text-[#94A3B8] hover:text-[#F8FAFC] transition-colors"
          >
            <Menu className="w-4 h-4" />
          </button>
        )}
        <div className="flex items-center space-x-2 text-xs min-w-0">
          <Activity className="w-3.5 h-3.5 text-[#06B6D4] shrink-0" />
          <span className="font-mono text-[#F8FAFC] font-semibold tracking-wider truncate">
            SENTINEL-SYSTEM-01
          </span>
          <span className="hidden sm:inline text-[#24354F]" aria-hidden="true">
            |
          </span>
          <span className="hidden sm:inline-flex items-center space-x-1.5 font-mono text-[11px] text-[#94A3B8] whitespace-nowrap">
            <span className="w-1.5 h-1.5 rounded-full bg-[#10B981]" aria-hidden="true" />
            <span>STATUS: SYSTEM ONLINE</span>
          </span>
        </div>
      </div>

      <div className="flex items-center space-x-4 text-xs shrink-0">
        <div className="hidden md:flex items-center space-x-2 bg-[#172438] px-3 py-1 rounded-md border border-[#24354F] text-[#94A3B8] font-mono text-[11px]">
          <Cpu className="w-3.5 h-3.5 text-[#06B6D4]" />
          <span>DETERMINISTIC FORENSIC ENGINE</span>
        </div>

        <div className="text-[#94A3B8] text-[11px] hidden xl:block font-mono whitespace-nowrap">
          {timeStr}
        </div>

        {user && (
          <span className="px-2.5 py-0.5 rounded-md text-[10px] font-mono font-semibold tracking-wider border border-[#3B82F6]/40 bg-[#3B82F6]/15 text-[#F8FAFC] uppercase whitespace-nowrap">
            {user.role}
          </span>
        )}
      </div>
    </header>
  );
}
