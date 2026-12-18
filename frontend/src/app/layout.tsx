import type { Metadata } from "next";
import { headers } from "next/headers";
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

export default async function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  // Reading x-nonce forces dynamic SSR rendering so Next.js attaches the per-request nonce to inline scripts.
  const nonce = (await headers()).get("x-nonce") || undefined;

  return (
    <html lang="en" className="dark" data-csp-nonce={nonce ? "active" : undefined}>
      <body className="bg-[#070A12] text-slate-100 min-h-screen">
        <AuthProvider>
          {children}
        </AuthProvider>
      </body>
    </html>
  );
}
