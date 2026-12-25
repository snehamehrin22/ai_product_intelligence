/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        studio: {
          canvas: "#0D0E14",
          rail: "#10121B",
          panel: "#141620",
          card: "#1B1E2B",
          hover: "#222638",
          line: "#262A3B",
          accent: "#6366F1",
          "accent-hover": "#5558E6",
          gold: "#F59E0B",
          "gold-dim": "rgba(245, 158, 11, 0.16)",
          text: "#F3F4F6",
          muted: "#9CA3AF",
          subtle: "#6B7280",
        },
      },
      fontFamily: {
        sans: ["Inter", "-apple-system", "BlinkMacSystemFont", "Segoe UI", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "SFMono-Regular", "Menlo", "monospace"],
      },
    },
  },
  plugins: [],
};
