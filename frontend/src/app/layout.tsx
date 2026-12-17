import type { Metadata } from "next";
import "./globals.css";
import { AuthProvider } from "@/lib/auth-context";

export const metadata: Metadata = {
  title: "SENTINEL ID — Evidence-Based Document Screening & Integrity Assessment",
  description:
    "Evidence-based document screening, non-probabilistic risk assessment, conditional QR/MRZ consistency checks, and internal SHA-256 hash-chain integrity logging.",
  icons: {
    icon: "/favicon.png",
    apple: "/sentinel-logo.png",
  },
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" className="dark">
      <body className="bg-[#070A12] text-slate-100 min-h-screen">
        <AuthProvider>
          {children}
        </AuthProvider>
      </body>
    </html>
  );
}
