/** Tailwind — scans app/ and components/ for class names.
 *  components/ arrives with its features (M4/M5); the pattern is ready. */
/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./app/**/*.{js,jsx}", "./components/**/*.{js,jsx}"],
  theme: {
    extend: {},
  },
  plugins: [],
};
