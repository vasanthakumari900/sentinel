"use client";

import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useAuth } from "@/lib/auth-context";
import {
  ShieldAlert,
  LayoutDashboard,
  PlusCircle,
  History,
  FileCheck2,
  ScanEye,
  Microscope,
  BarChart3,
  Blocks,
  ScrollText,
  Settings
} from "lucide-react";

export default function Sidebar() {
  const pathname = usePathname();
  const { user, switchRole, isAdmin, isInvestigator } = useAuth();

  const navItems = [
    { label: "DASHBOARD", href: "/dashboard", icon: LayoutDashboard, show: true },
    { label: "NEW SCREENING", href: "/screening/new", icon: PlusCircle, show: isInvestigator },
    { label: "SCREENING HISTORY", href: "/history", icon: History, show: true },
    { label: "DOCUMENT VERIFICATION", href: "/verify", icon: FileCheck2, show: true },
    { label: "IDENTITY ANALYSIS", href: "/dashboard", icon: ScanEye, show: true },
    { label: "AI FORENSICS", href: "/forensics", icon: Microscope, show: true },
    { label: "FRAUD RISK & ANALYTICS", href: "/analytics", icon: BarChart3, show: true },
    { label: "BLOCKCHAIN LEDGER", href: "/ledger", icon: Blocks, show: true },
    { label: "AUDIT LOGS", href: "/audit", icon: ScrollText, show: isAdmin },
    { label: "SETTINGS", href: "/settings", icon: Settings, show: isAdmin },
  ];

  return (
    <aside className="w-64 bg-black border-r border-zinc-800 flex flex-col justify-between shrink-0 select-none">
      <div>
        {/* Brand Header */}
        <div className="p-5 border-b border-zinc-800 flex items-center space-x-3">
          <div className="w-9 h-9 rounded-lg bg-white flex items-center justify-center text-black font-bold shadow-sm">
            <ShieldAlert className="w-5 h-5 text-black" />
          </div>
          <div>
            <span className="font-bold text-white tracking-widest text-sm">SENTINEL ID</span>
            <div className="text-[10px] text-zinc-400 font-mono tracking-widest uppercase">MHA • SIH26188</div>
          </div>
        </div>

        {/* Navigation Items */}
        <nav className="p-3 space-y-1">
          {navItems
            .filter((item) => item.show)
            .map((item) => {
              const Icon = item.icon;
              const isActive = pathname === item.href || (item.href !== "/dashboard" && pathname.startsWith(item.href));

              return (
                <Link
                  key={item.label}
                  href={item.href}
                  className={`flex items-center space-x-3 px-3 py-2.5 rounded-lg text-xs font-mono tracking-wide transition-all ${
                    isActive
                      ? "bg-zinc-800 text-white border border-zinc-700 font-bold"
                      : "text-zinc-400 hover:text-white hover:bg-zinc-900"
                  }`}
                >
                  <Icon className={`w-4 h-4 ${isActive ? "text-white" : "text-zinc-400"}`} />
                  <span>{item.label}</span>
                </Link>
              );
            })}
        </nav>
      </div>

      {/* User Info & Role Switcher Footer */}
      <div className="p-4 border-t border-zinc-800 bg-zinc-950 space-y-3">
        <div className="flex items-center space-x-3">
          <div className="w-7 h-7 rounded-full bg-zinc-800 border border-zinc-700 flex items-center justify-center text-xs font-bold text-white shrink-0">
            {user.name.charAt(0)}
          </div>
          <div className="overflow-hidden">
            <p className="text-xs font-semibold text-zinc-200 truncate">{user.name}</p>
            <p className="text-[10px] text-zinc-400 font-mono">{user.role}</p>
          </div>
        </div>

        {/* Quick Role Switcher */}
        <div className="pt-1">
          <label className="text-[9px] font-mono text-zinc-500 uppercase tracking-wider block mb-1">
            ACTIVE ROLE (INSTANT SWITCH)
          </label>
          <select
            value={user.role}
            onChange={(e) => switchRole(e.target.value as any)}
            className="w-full bg-zinc-900 border border-zinc-700 text-zinc-200 text-[11px] font-mono rounded px-2 py-1.5 outline-none hover:border-zinc-500 cursor-pointer"
          >
            <option value="ADMINISTRATOR">ADMINISTRATOR</option>
            <option value="INVESTIGATOR">INVESTIGATOR</option>
            <option value="VERIFICATION_OFFICER">VERIFICATION OFFICER</option>
          </select>
        </div>
      </div>
    </aside>
  );
}
