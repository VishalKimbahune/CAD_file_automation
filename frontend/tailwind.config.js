/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        cad: {
          bg: "#131519",
          panel: "#1a1d23",
          surface: "#22262e",
          elevated: "#2a2f39",
          border: "#323844",
          text: "#e5e7eb",
          muted: "#9ca3af",
          accent: "#3b82f6",
          accentHover: "#2563eb",
        },
      },
      fontFamily: {
        sans: ["Inter", "Segoe UI", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono", "Consolas", "monospace"],
      },
    },
  },
  plugins: [],
};
