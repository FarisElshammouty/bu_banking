// CRA wires this file into every Jest run.
// Adds Jest-DOM matchers (toBeInTheDocument, toHaveTextContent, etc.)
// and provides a single place for cross-test polyfills.
import '@testing-library/jest-dom';

// Silence React Router v6 future-flag warnings that add noise to test output.
const originalWarn = console.warn;
console.warn = (...args) => {
  const msg = typeof args[0] === 'string' ? args[0] : '';
  if (msg.includes('React Router Future Flag')) return;
  originalWarn.apply(console, args);
};

// jsdom doesn't implement window.matchMedia; a couple of libraries call it.
if (typeof window !== 'undefined' && !window.matchMedia) {
  window.matchMedia = () => ({
    matches: false,
    addListener: () => {},
    removeListener: () => {},
    addEventListener: () => {},
    removeEventListener: () => {},
  });
}
