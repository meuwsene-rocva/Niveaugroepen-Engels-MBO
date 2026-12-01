import '@testing-library/jest-dom/vitest';
import { cleanup } from '@testing-library/react';
import { afterEach, vi } from 'vitest';

// Provide safe jsdom stubs for print, Blob URLs, and HTMLMediaElement controls
if (typeof window !== 'undefined') {
  Object.defineProperty(window, 'print', {
    writable: true,
    configurable: true,
    value: vi.fn(),
  });

  if (typeof URL.createObjectURL !== 'function') {
    Object.defineProperty(URL, 'createObjectURL', {
      writable: true,
      configurable: true,
      value: vi.fn(() => 'blob:mock-object-url'),
    });
  }

  if (typeof URL.revokeObjectURL !== 'function') {
    Object.defineProperty(URL, 'revokeObjectURL', {
      writable: true,
      configurable: true,
      value: vi.fn(),
    });
  }

  if (typeof window.HTMLMediaElement !== 'undefined') {
    Object.defineProperty(window.HTMLMediaElement.prototype, 'load', {
      writable: true,
      configurable: true,
      value: vi.fn(),
    });
    Object.defineProperty(window.HTMLMediaElement.prototype, 'play', {
      writable: true,
      configurable: true,
      value: vi.fn(() => Promise.resolve()),
    });
    Object.defineProperty(window.HTMLMediaElement.prototype, 'pause', {
      writable: true,
      configurable: true,
      value: vi.fn(),
    });
  }
}

afterEach(() => {
  cleanup();
  window.localStorage.clear();
  vi.clearAllMocks();
});
