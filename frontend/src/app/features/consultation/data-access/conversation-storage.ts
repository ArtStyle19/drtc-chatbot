import { isPlatformBrowser } from '@angular/common';
import { inject, PLATFORM_ID, Service } from '@angular/core';

import { ConversationTurn, MAX_KEPT_TURNS } from './conversation';

const STORAGE_KEY = 'drtc-chatbot.conversation';
const VERSION = 1;

interface Stored {
  readonly version: number;
  readonly turns: readonly ConversationTurn[];
}

/**
 * The conversation of THIS tab (spec 006): `sessionStorage`, so it survives a reload and is gone when the tab
 * closes. The server keeps nothing. Only what the server returned is stored (the questions already masked).
 * SSR-safe, and a blocked storage (strict private mode) only means the conversation lives while the page is open.
 */
@Service()
export class ConversationStorage {
  private readonly platformId = inject(PLATFORM_ID);

  load(): ConversationTurn[] {
    if (!isPlatformBrowser(this.platformId)) return [];
    try {
      const raw = sessionStorage.getItem(STORAGE_KEY);
      if (!raw) return [];
      const stored = JSON.parse(raw) as Partial<Stored> | null;
      if (stored?.version !== VERSION || !Array.isArray(stored.turns)) return [];
      return stored.turns.filter((turn) => turn && typeof turn.asked === 'string' && turn.result);
    } catch {
      return [];
    }
  }

  save(turns: readonly ConversationTurn[]): void {
    if (!isPlatformBrowser(this.platformId)) return;
    try {
      const stored: Stored = { version: VERSION, turns: turns.slice(-MAX_KEPT_TURNS) };
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify(stored));
    } catch {
      // Full or blocked: the conversation stays in memory for this page.
    }
  }

  clear(): void {
    if (!isPlatformBrowser(this.platformId)) return;
    try {
      sessionStorage.removeItem(STORAGE_KEY);
    } catch {
      // Nothing to clear.
    }
  }
}
