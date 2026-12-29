import type { Config } from "tailwindcss";

// 设计系统 v2：深墨蓝金融终端 × 铜金点缀（2026-12-15 升级）
// 保留青色主色 #0891B2 用于链接/图表；页面骨架改用 ink/paper/brass
const config: Config = {
  content: ["./src/app/**/*.{ts,tsx}", "./src/components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        primary: {
          DEFAULT: "#0891B2",
          foreground: "#ECFEFF",
        },
        ink: {
          DEFAULT: "#0b1b2b",
          2: "#12304a",
        },
        paper: "#f6f5f1",
        brass: {
          DEFAULT: "#b45309",
          light: "#d97706",
        },
        petrol: "#0e7490",
      },
      fontFamily: {
        sans: ["Inter", "PingFang SC", "Microsoft YaHei", "sans-serif"],
        display: ["Georgia", "Noto Serif SC", "Source Han Serif SC", "SimSun", "serif"],
      },
    },
  },
  plugins: [],
};

export default config;
