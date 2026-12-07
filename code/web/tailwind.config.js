/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter", "ui-sans-serif", "system-ui", "-apple-system", "BlinkMacSystemFont", "Segoe UI", "Roboto", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "SFMono-Regular", "Menlo", "Monaco", "Consolas", "monospace"],
      },
      colors: {
        // one restrained accent (deep blue); every existing "indigo" utility resolves to it
        indigo: {
          50: "#F0F4F8", 100: "#DCE6F0", 200: "#BACDE0", 300: "#8DAACA", 400: "#5A82AD",
          500: "#34618F", 600: "#1F4E7F", 700: "#193F68", 800: "#143353", 900: "#102942",
        },
        rw: {
          bg: "#F4F5F6",
          surface: "#FAFBFC",
          card: "#FFFFFF",
          border: "#D9DDE3",
          ink: "#131A24",
          muted: "#5B6573",
          nav: "#14202E",
          navhover: "#1E2D40",
          accent: "#1F4E7F",
          emerging: "#B91C1C",
          investigate: "#B45309",
          watch: "#1D4ED8",
          novel: "#6D28D9",
          resolving: "#047857",
        },
      },
      borderRadius: { DEFAULT: "2px", md: "3px", lg: "4px", xl: "4px", "2xl": "6px" },
      boxShadow: {
        card: "none",
        lift: "0 1px 2px rgba(19, 26, 36, 0.08)",
        pop: "0 8px 24px rgba(19, 26, 36, 0.18)",
      },
      keyframes: {
        "fade-in": { from: { opacity: "0" }, to: { opacity: "1" } },
        "slide-up": { from: { opacity: "0", transform: "translateY(6px)" }, to: { opacity: "1", transform: "translateY(0)" } },
        "slide-in-right": { from: { transform: "translateX(100%)" }, to: { transform: "translateX(0)" } },
        "slide-in-left": { from: { transform: "translateX(-100%)" }, to: { transform: "translateX(0)" } },
        pulse2: { "0%,100%": { opacity: "1" }, "50%": { opacity: ".45" } },
      },
      animation: {
        "fade-in": "fade-in 150ms ease-out",
        "slide-up": "slide-up 200ms ease-out",
        "slide-in-right": "slide-in-right 220ms ease-out",
        "slide-in-left": "slide-in-left 200ms ease-out",
        pulse2: "pulse2 1.6s ease-in-out infinite",
      },
    },
  },
  plugins: [],
};
