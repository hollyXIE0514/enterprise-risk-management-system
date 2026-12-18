import type { Config } from "tailwindcss";

// 设计系统：design-system/riskcase/MASTER.md（极简单栏 + Flat Design，
// 青色主色 #0891B2 / 浅底，无渐变无阴影，150-200ms 过渡）
const config: Config = {
  content: ["./src/app/**/*.{ts,tsx}", "./src/components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        primary: {
          DEFAULT: "#0891B2",
          foreground: "#ECFEFF",
        },
      },
      fontFamily: {
        sans: ["Inter", "PingFang SC", "Microsoft YaHei", "sans-serif"],
      },
    },
  },
  plugins: [],
};

export default config;
