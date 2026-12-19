/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        obsidian: {
          950: '#07090f',
          900: '#0d111b',
          850: '#131926',
          800: '#1a2234',
        },
        marigold: {
          400: '#fbbf24',
          500: '#f59e0b',
          600: '#d97706',
        },
      },
      boxShadow: {
        'glow-cyan': '0 0 0 2px rgba(34, 211, 238, 0.9), 0 0 22px rgba(34, 211, 238, 0.45)',
        'glow-gold': '0 0 0 2px rgba(251, 191, 36, 0.95), 0 0 20px rgba(245, 158, 11, 0.35)',
        'glow-rose': '0 0 0 2px rgba(244, 63, 94, 0.9), 0 0 20px rgba(244, 63, 94, 0.35)',
      },
    },
  },
  plugins: [],
}
