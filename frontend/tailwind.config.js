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
        cyber: {
          bg: "#000000",
          surface: "#09090B",
          card: "#121214",
          border: "#27272A",
          cyan: "#FFFFFF",
          blue: "#D4D4D8",
          glow: "rgba(255, 255, 255, 0.1)",
          success: "#E4E4E7",
          warning: "#A1A1AA",
          danger: "#EF4444",
        }
      },
      fontFamily: {
        mono: ["ui-monospace", "SFMono-Regular", "Menlo", "Monaco", "Consolas", "Liberation Mono", "monospace"],
      }
    },
  },
  plugins: [],
};
