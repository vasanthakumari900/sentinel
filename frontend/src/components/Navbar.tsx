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
    <header className="h-14 bg-black/90 backdrop-blur border-b border-zinc-800 px-4 sm:px-6 flex items-center justify-between shrink-0">
      <div className="flex items-center space-x-3 sm:space-x-4">
        {onOpenMobileMenu && (
          <button
            type="button"
            onClick={onOpenMobileMenu}
            aria-label="Open navigation menu"
            className="lg:hidden p-1.5 rounded bg-zinc-900 border border-zinc-800 text-zinc-300 hover:text-white"
          >
            <Menu className="w-4 h-4" />
          </button>
        )}
        <div className="flex items-center space-x-2 text-xs text-zinc-400">
          <Activity className="w-3.5 h-3.5 text-white" />
          <span className="font-mono text-white font-bold tracking-wider">SENTINEL-SYSTEM-01</span>
          <span className="text-zinc-700">|</span>
          <span className="hidden sm:inline font-mono text-[11px] text-zinc-400">STATUS: SYSTEM ONLINE</span>
        </div>
      </div>

      <div className="flex items-center space-x-5 text-xs font-mono">
        <div className="hidden md:flex items-center space-x-2 bg-zinc-900 px-3 py-1 rounded border border-zinc-800 text-zinc-300">
          <Cpu className="w-3.5 h-3.5 text-zinc-400" />
          <span>DETERMINISTIC FORENSIC ENGINE</span>
        </div>

        <div className="text-zinc-500 text-[11px] hidden lg:block font-mono">
          {timeStr}
        </div>

        {user && (
          <div className="flex items-center space-x-2">
            <span className="px-2.5 py-0.5 rounded text-[10px] font-mono font-bold tracking-wider border border-zinc-700 bg-zinc-900 text-white uppercase">
              {user.role}
            </span>
          </div>
        )}
      </div>
    </header>
  );
}
