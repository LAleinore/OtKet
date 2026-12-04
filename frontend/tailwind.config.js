/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        base: '#081321',
        panel: '#101E30',
        card: '#14243A',
        line: '#22364F',
        primary: '#168BFF',
        cyan: '#36D5F2',
        ok: '#21C98B',
        warn: '#FFBD45',
        crit: '#FF4B4B',
        fault: '#7C8BA1',
        ink: '#F4F7FC',
        muted: '#94A7BC',
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', 'Segoe UI', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'monospace'],
      },
      boxShadow: {
        card: '0 1px 0 rgba(255,255,255,0.03) inset, 0 8px 24px rgba(0,0,0,0.25)',
        glowc: '0 0 0 1px rgba(255,75,75,0.5), 0 0 24px rgba(255,75,75,0.25)',
      },
    },
  },
  plugins: [],
};
