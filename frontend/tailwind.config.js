/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        // Semantic Midnight Security design tokens (preferred for new/refactored UI)
        background: "var(--sentinel-bg)",
        surface: "var(--sentinel-surface)",
        card: "var(--sentinel-card)",
        inset: "var(--sentinel-inset)",
        "surface-hover": "var(--sentinel-hover)",
        "border-subtle": "var(--sentinel-border)",
        "border-strong": "var(--sentinel-border-strong)",
        primary: {
          DEFAULT: "var(--sentinel-primary)",
          hover: "var(--sentinel-primary-hover)",
        },
        accent: "var(--sentinel-accent)",
        "text-primary": "var(--sentinel-text-primary)",
        "text-secondary": "var(--sentinel-text-secondary)",
        "text-muted": "var(--sentinel-text-muted)",
        status: {
          success: "var(--sentinel-success)",
          warning: "var(--sentinel-warning)",
          error: "var(--sentinel-error)",
          "error-text": "var(--sentinel-error-text)",
        },
        // Retained Midnight palette aliases for compatibility
        midnight: {
          bg: "#0B1220",
          sidebar: "#111C2E",
          card: "#172438",
          inset: "#0F1A2C",
          hover: "#1E2F4A",
          border: "#24354F",
          borderHover: "#334B6E",
          primary: "#2563EB",
          secondary: "#06B6D4",
          success: "#10B981",
          warning: "#F59E0B",
          danger: "#EF4444",
          text: "#F8FAFC",
          muted: "#94A3B8",
        },
      },
      fontFamily: {
        sans: [
          "var(--font-inter)",
          "Inter",
          "system-ui",
          "-apple-system",
          "Segoe UI",
          "Roboto",
          "sans-serif",
        ],
        mono: [
          "var(--font-jetbrains-mono)",
          "JetBrains Mono",
          "ui-monospace",
          "SFMono-Regular",
          "Menlo",
          "Monaco",
          "Consolas",
          "Liberation Mono",
          "monospace",
        ],
      },
    },
  },
  plugins: [],
};
