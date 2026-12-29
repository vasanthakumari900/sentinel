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
        // Semantic SENTINEL — AURELION design tokens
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
        gold: {
          DEFAULT: "#D6B36A",
          soft: "#F0D9A3",
          muted: "#A98B51",
        },
        teal: {
          DEFAULT: "#55D6C2",
          ice: "#55D6C2",
        },
        aurelion: {
          deep: "#0A1422",
          navy: "#101C2C",
          slate: "#1B2A3C",
          surface: "#243449",
          gold: "#D6B36A",
          goldSoft: "#F0D9A3",
          goldMuted: "#A98B51",
          teal: "#55D6C2",
          text: "#F5F7FA",
          secondary: "#9AA9BA",
          muted: "#718096",
        },
        accent: "var(--sentinel-accent)",
        "text-primary": "var(--sentinel-text-primary)",
        "text-secondary": "var(--sentinel-text-secondary)",
        "text-muted": "var(--sentinel-text-muted)",
        "text-dim": "var(--sentinel-text-dim)",
        status: {
          success: "var(--sentinel-success)",
          warning: "var(--sentinel-warning)",
          review: "var(--sentinel-review)",
          error: "var(--sentinel-error)",
          "error-text": "var(--sentinel-error-text)",
        },
        // Retained midnight alias mapped to AURELION for legacy class compatibility
        midnight: {
          bg: "#0A1422",
          sidebar: "#101C2C",
          card: "#1B2A3C",
          inset: "#101C2C",
          hover: "#243449",
          border: "#243449",
          borderHover: "#A98B51",
          primary: "#D6B36A",
          secondary: "#55D6C2",
          success: "#22C55E",
          warning: "#FBBF24",
          danger: "#F87171",
          text: "#F5F7FA",
          muted: "#9AA9BA",
        },
      },
      keyframes: {
        "aurelion-float": {
          "0%, 100%": { transform: "translateY(0px)" },
          "50%": { transform: "translateY(-8px)" },
        },
      },
      animation: {
        "aurelion-float": "aurelion-float 6.5s ease-in-out infinite",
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
