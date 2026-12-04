import { PLATFORM_ID } from '@angular/core';
import { TestBed } from '@angular/core/testing';

import { ANSWER } from '../testing';
import { ConversationTurn, historyOf, MAX_CONCLUSION_LENGTH } from './conversation';
import { ConversationStorage } from './conversation-storage';

function turn(id: number, conclusion: string): ConversationTurn {
  return {
    id,
    asked: `¿Pregunta ${id}?`,
    result: {
      ...ANSWER,
      question: {
        asked: `¿Pregunta ${id}?`,
        used: `¿Completa ${id}?`,
        mode: 'reformulated',
        cause: null,
      },
      answer: {
        ...ANSWER.answer!,
        sections: {
          ...ANSWER.answer!.sections,
          conclusion: [
            { text: conclusion, kind: 'rule', citations: [] },
            { text: 'Segunda.', kind: 'rule', citations: [] },
          ],
        },
      },
    },
  };
}

describe('historyOf', () => {
  it('joins the conclusion claims and cuts a long conclusion at a word, within the server limit', () => {
    const [prior] = historyOf([turn(1, 'palabra '.repeat(300))]);

    expect(prior.question).toBe('¿Completa 1?');
    expect(prior.conclusion!.length).toBeLessThanOrEqual(MAX_CONCLUSION_LENGTH);
    expect(prior.conclusion!.endsWith(' ')).toBe(false);
    expect(historyOf([turn(2, 'Primera.')])[0].conclusion).toBe('Primera. Segunda.');
  });
});

describe('ConversationStorage', () => {
  beforeEach(() => sessionStorage.clear());

  it('keeps the turns of the tab in sessionStorage, never in localStorage', () => {
    const storage = TestBed.inject(ConversationStorage);

    storage.save([turn(1, 'C.')]);

    expect(storage.load().map((t) => t.id)).toEqual([1]);
    expect(localStorage.getItem('drtc-chatbot.conversation')).toBeNull();
    storage.clear();
    expect(storage.load()).toEqual([]);
  });

  it('ignores what it cannot read (another version, broken text) instead of failing', () => {
    const storage = TestBed.inject(ConversationStorage);

    sessionStorage.setItem('drtc-chatbot.conversation', '{"version":0,"turns":[]}');
    expect(storage.load()).toEqual([]);
    sessionStorage.setItem('drtc-chatbot.conversation', '{nope');
    expect(storage.load()).toEqual([]);
  });

  it('keeps at most twenty turns', () => {
    const storage = TestBed.inject(ConversationStorage);

    storage.save(Array.from({ length: 25 }, (_, i) => turn(i + 1, 'C.')));

    expect(storage.load().map((t) => t.id)).toEqual(Array.from({ length: 20 }, (_, i) => i + 6));
  });

  it('on the server it reads and writes nothing', () => {
    TestBed.configureTestingModule({ providers: [{ provide: PLATFORM_ID, useValue: 'server' }] });
    const storage = TestBed.inject(ConversationStorage);

    storage.save([turn(1, 'C.')]);

    expect(storage.load()).toEqual([]);
    expect(sessionStorage.getItem('drtc-chatbot.conversation')).toBeNull();
  });
});
