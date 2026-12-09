import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";

// Avisos de migração para o React Router 7 (o app ainda está no 6): só ruído nos testes.
const avisar = console.warn;
beforeEach(() => {
  vi.spyOn(console, "warn").mockImplementation((...a: unknown[]) => {
    if (!String(a[0]).includes("React Router Future Flag Warning")) avisar(...a);
  });
});

afterEach(cleanup);
