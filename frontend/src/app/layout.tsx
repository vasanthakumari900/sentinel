import type { Metadata } from "next";
import { headers } from "next/headers";
import { Inter, JetBrains_Mono, Space_Grotesk } from "next/font/google";
import "./globals.css";
import { AuthProvider } from "@/lib/auth-context";
import { FacilityWorldProvider } from "@/components/world/FacilityWorldContext";
import FacilityWorldCanvas from "@/components/world/FacilityWorldCanvas";

const inter = Inter({
  subsets: ["latin"],
  weight: ["400", "500", "600", "700", "800"],
  variable: "--font-inter",
  display: "swap",
  fallback: ["system-ui", "-apple-system", "Segoe UI", "Roboto", "sans-serif"],
});

const spaceGrotesk = Space_Grotesk({
  subsets: ["latin"],
  weight: ["500", "600", "700"],
  variable: "--font-space-grotesk",
  display: "swap",
  fallback: ["Inter", "system-ui", "sans-serif"],
});

const jetbrainsMono = JetBrains_Mono({
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
  variable: "--font-jetbrains-mono",
  display: "swap",
  fallback: ["ui-monospace", "SFMono-Regular", "Menlo", "Consolas", "monospace"],
});

export const metadata: Metadata = {
  title: "SENTINEL ID — AURELION 3D | Intelligence Beyond Verification",
  description:
    "Evidence-based identity and document screening platform featuring preprocessing, OCR extraction, classification, forensic diagnostics, non-probabilistic trust assessment, and HMAC-chained audit integrity.",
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
    <html
      lang="en"
      className={`dark ${inter.variable} ${spaceGrotesk.variable} ${jetbrainsMono.variable}`}
      data-csp-nonce={nonce ? "active" : undefined}
    >
      <body className="bg-[#040812] text-[#F5F7FA] font-sans antialiased min-h-screen">
        <AuthProvider>
          <FacilityWorldProvider>
            <FacilityWorldCanvas />
            {children}
          </FacilityWorldProvider>
        </AuthProvider>
      </body>
    </html>
  );
}
