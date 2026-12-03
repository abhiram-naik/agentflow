import { createContext, useContext } from "react";
import type { RunState } from "./types";

export const RunContext = createContext<{ run: RunState | null; now: number }>({ run: null, now: 0 });
export const useRunContext = () => useContext(RunContext);
