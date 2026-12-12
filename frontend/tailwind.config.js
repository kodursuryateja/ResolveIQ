/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        storm: {
          DEFAULT: "#344054",
          deep: "#1E293B",
          darker: "#16202E",
        },
        sky: {
          pale: "#DCEAF7",
        },
        ice: "#EDF4FC",
        cloud: "#F8FAFC",
        slate: {
          650: "#4B5563",
        },
        steel: {
          DEFAULT: "#7EA5C7",
          dark: "#5E88AC",
        },
        border: "#E2E8F0",
        success: "#15803D",
        warning: "#D97706",
        critical: "#DC2626",
      },
      fontFamily: {
        sans: [
          "Inter",
          "ui-sans-serif",
          "system-ui",
          "-apple-system",
          "Segoe UI",
          "Roboto",
          "Helvetica Neue",
          "Arial",
          "sans-serif",
        ],
        mono: ["JetBrains Mono", "ui-monospace", "SFMono-Regular", "Consolas", "monospace"],
      },
      boxShadow: {
        card: "0 1px 2px 0 rgba(30, 41, 59, 0.04), 0 1px 3px 0 rgba(30, 41, 59, 0.06)",
        lift: "0 10px 30px -12px rgba(30, 41, 59, 0.25)",
        inset: "inset 0 1px 0 0 rgba(255,255,255,0.06)",
      },
      borderRadius: {
        xl: "0.875rem",
        "2xl": "1.125rem",
      },
      keyframes: {
        "pulse-soft": {
          "0%, 100%": { opacity: "1" },
          "50%": { opacity: "0.45" },
        },
        "slide-up": {
          from: { opacity: "0", transform: "translateY(6px)" },
          to: { opacity: "1", transform: "translateY(0)" },
        },
        shimmer: {
          "100%": { transform: "translateX(100%)" },
        },
        "credential-glow": {
          "0%": {
            boxShadow:
              "0 0 0 0 rgba(126,165,199,0), 0 36px 100px -32px rgba(2,8,20,0.9)",
          },
          "35%": {
            boxShadow:
              "0 0 0 7px rgba(126,165,199,0.22), 0 36px 100px -32px rgba(2,8,20,0.9)",
          },
          "100%": {
            boxShadow:
              "0 0 0 0 rgba(126,165,199,0), 0 36px 100px -32px rgba(2,8,20,0.9)",
          },
        },
        "field-fill": {
          "0%": { backgroundColor: "rgba(255,255,255,0.8)", borderColor: "rgba(255,255,255,0.7)" },
          "35%": { backgroundColor: "rgba(220,234,247,0.95)", borderColor: "rgba(126,165,199,0.9)" },
          "100%": { backgroundColor: "rgba(255,255,255,0.8)", borderColor: "rgba(255,255,255,0.7)" },
        },
      },
      animation: {
        "pulse-soft": "pulse-soft 2s ease-in-out infinite",
        "slide-up": "slide-up 0.25s ease-out both",
        "credential-glow": "credential-glow 1.1s ease-out",
        "field-fill": "field-fill 1.4s ease-out",
      },
    },
  },
  plugins: [],
};
