import "@testing-library/jest-dom/vitest";

// jsdom does not implement the canvas 2D context. The login 3D scene degrades
// gracefully when the context is unavailable, so return null instead of letting
// jsdom print a "not implemented" error for every render.
Object.defineProperty(HTMLCanvasElement.prototype, "getContext", {
  configurable: true,
  writable: true,
  value: () => null,
});
