import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach } from "vitest";

import { resetCorpus } from "./responses";

beforeEach(() => {
  resetCorpus();
});

afterEach(() => {
  cleanup();
});
