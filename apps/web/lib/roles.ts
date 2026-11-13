import type { Role } from './api';

const RANK: Record<Role, number> = { viewer: 0, analyst: 1, manager: 2, executive: 3 };

/** Mirrors the API's role hierarchy so the UI only offers actions the server will accept. */
export function atLeast(role: Role | undefined | null, min: Role): boolean {
  return !!role && RANK[role] >= RANK[min];
}
