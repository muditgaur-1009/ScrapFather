import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./app/**/*.{ts,tsx}",
    "./components/**/*.{ts,tsx}",
    "./lib/**/*.{ts,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        bg: "#0b0a08",
        paper: "#1a140d",
        paperLight: "#2a2015",
        gold: "#c9a24a",
        goldDim: "#8a6f2c",
        goldBright: "#e6c266",
        ink: "#e8dfcf",
        inkDim: "#a89c86",
        blood: "#6b0f0f",
      },
      fontFamily: {
        serif: ['"Crimson Pro"', "Georgia", "serif"],
        display: ['"Cinzel"', "Georgia", "serif"],
      },
      boxShadow: {
        gold: "0 0 24px rgba(201, 162, 74, 0.35)",
      },
      keyframes: {
        flicker: {
          "0%, 100%": { opacity: "1" },
          "50%": { opacity: "0.85" },
        },
      },
      animation: {
        flicker: "flicker 3s ease-in-out infinite",
      },
    },
  },
  plugins: [],
};

export default config;
