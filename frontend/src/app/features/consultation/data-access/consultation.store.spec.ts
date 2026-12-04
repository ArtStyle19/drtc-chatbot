import { HttpErrorResponse } from '@angular/common/http';
import { TestBed } from '@angular/core/testing';
import { Observable, Subscriber } from 'rxjs';

import { AnswerEvent, ConsultationEvent, ConsultationRequest } from '../../../core/api/models';
import { ConsultationApi } from './consultation-api';
import { ConsultationStore } from './consultation.store';
import { ConversationTurn } from './conversation';
import { ConversationStorage } from './conversation-storage';
import { FeedbackApi } from './feedback-api';
import { FeedbackRecorded, FeedbackRequest } from '../../../core/api/models';
import { SOURCE } from '../testing';

const ANSWER: AnswerEvent = {
  type: 'answer',
  outcome: 'answer',
  request_id: 'r1',
  redactions: [{ kind: 'dni', count: 1 }],
  sources: [],
  answer: {
    sections: { conclusion: [], legal_basis: [], analysis: [], exceptions_and_limits: [] },
    omitted_claims: 0,
    validity_statement: 'No se presenta como vigente.',
    evidence_state: { cited: 1, verified_current: 0, unverified: 1 },
    disclaimer: 'Herramienta orientativa.',
  },
  abstention: null,
  generator: { provider: 'fake', model: 'extractive-demo', demo: true },
};

interface Call {
  readonly question: string;
  readonly request: ConsultationRequest;
  readonly subscriber: Subscriber<ConsultationEvent>;
  cancelled: boolean;
}

/** A server we can talk for: every call is a stream we feed by hand and whose cancellation we can see. */
class FakeApi {
  readonly calls: Call[] = [];

  stream(request: ConsultationRequest): Observable<ConsultationEvent> {
    return new Observable<ConsultationEvent>((subscriber) => {
      const call: Call = { question: request.question, request, subscriber, cancelled: false };
      this.calls.push(call);
      return () => (call.cancelled = true);
    });
  }
}

class FakeFeedback {
  readonly sent: FeedbackRequest[] = [];
  readonly replies: Subscriber<FeedbackRecorded>[] = [];

  vote(request: FeedbackRequest): Observable<FeedbackRecorded> {
    this.sent.push(request);
    return new Observable<FeedbackRecorded>((subscriber) => {
      this.replies.push(subscriber);
    });
  }
}

/** The tab's storage, in memory: what was saved last, and what a reload would find. */
class MemoryStorage {
  saved: ConversationTurn[] = [];
  cleared = 0;

  load(): ConversationTurn[] {
    return this.saved;
  }
  save(turns: readonly ConversationTurn[]): void {
    this.saved = [...turns];
  }
  clear(): void {
    this.saved = [];
    this.cleared++;
  }
}

describe('ConsultationStore', () => {
  let api: FakeApi;
  let storage: MemoryStorage;
  let feedback: FakeFeedback;
  let store: InstanceType<typeof ConsultationStore>;

  beforeEach(() => {
    api = new FakeApi();
    storage = new MemoryStorage();
    feedback = new FakeFeedback();
    TestBed.configureTestingModule({
      providers: [
        ConsultationStore,
        { provide: ConsultationApi, useValue: api },
        { provide: ConversationStorage, useValue: storage },
        { provide: FeedbackApi, useValue: feedback },
      ],
    });
    store = TestBed.inject(ConsultationStore);
  });

  function answered(question: string, conclusion: string, used = question): AnswerEvent {
    return {
      ...ANSWER,
      redactions: [],
      question: { asked: question, used, mode: 'original', cause: null },
      answer: {
        ...ANSWER.answer!,
        sections: {
          ...ANSWER.answer!.sections,
          conclusion: [{ text: conclusion, kind: 'rule', citations: [] }],
        },
      },
    };
  }

  function finishTurn(question: string, conclusion = 'Conclusión.'): void {
    store.ask(question);
    api.calls.at(-1)!.subscriber.next(answered(question, conclusion));
  }

  it('starts idle and does nothing for an empty question', () => {
    store.ask('   ');

    expect(store.status()).toBe('idle');
    expect(api.calls).toHaveLength(0);
  });

  it('follows the stages, shows the sources as soon as they arrive and ends with the answer', () => {
    store.ask('¿Cuándo se cancela?');
    const { subscriber } = api.calls[0];
    expect(store.status()).toBe('streaming');

    subscriber.next({ type: 'stage', stage: 'searching' });
    expect(store.stage()).toBe('searching');
    subscriber.next({ type: 'sources', sources: [], redactions: [{ kind: 'dni', count: 1 }] });
    expect(store.redactions()).toEqual([{ kind: 'dni', count: 1 }]);
    subscriber.next(ANSWER);
    subscriber.complete();

    expect(store.status()).toBe('done');
    expect(store.answer()).not.toBeNull();
    expect(store.generator()?.demo).toBe(true);
    expect(store.error()).toBeNull();
  });

  it('keeps an abstention as the result, not as an error', () => {
    store.ask('¿Algo?');

    api.calls[0].subscriber.next({
      ...ANSWER,
      type: 'abstention',
      outcome: 'abstention',
      answer: null,
      abstention: {
        reason: 'out_of_scope',
        message: 'Fuera del alcance.',
        missing_information: null,
      },
    });
    api.calls[0].subscriber.complete();

    expect(store.status()).toBe('done');
    expect(store.abstention()?.reason).toBe('out_of_scope');
    expect(store.answer()).toBeNull();
  });

  it('counts only the first terminal event: whatever comes after it is ignored', () => {
    store.ask('¿Algo?');
    const { subscriber } = api.calls[0];

    subscriber.next(ANSWER);
    subscriber.next({ type: 'error', code: 'internal_error', message: 'late' });
    subscriber.next({ type: 'stage', stage: 'drafting' });

    expect(store.status()).toBe('done');
    expect(store.stage()).toBeNull();
    expect(store.error()).toBeNull();
  });

  it('a new question cancels the one in flight and an old answer can never overwrite the new one', () => {
    store.ask('primera');
    store.ask('segunda');

    expect(api.calls[0].cancelled).toBe(true);
    api.calls[0].subscriber.next(ANSWER); // arrives late, from a request nobody listens to
    expect(store.status()).toBe('streaming');
    api.calls[1].subscriber.next({
      ...ANSWER,
      request_id: 'r2',
      generator: { provider: 'gemini', model: 'm', demo: false },
    });
    expect(store.result()?.request_id).toBe('r2');
  });

  it('a stream that closes without a terminal event is an error, never an endless spinner', () => {
    store.ask('¿Algo?');

    api.calls[0].subscriber.next({ type: 'stage', stage: 'drafting' });
    api.calls[0].subscriber.complete();

    expect(store.status()).toBe('error');
    expect(store.error()).toContain('La conexión se cerró');
  });

  it('turns an http refusal into a message for people (the 429 speaks Spanish already)', () => {
    store.ask('¿Algo?');

    api.calls[0].subscriber.error(
      new HttpErrorResponse({
        status: 429,
        error: { code: 'rate_limited', detail: 'Hizo demasiadas consultas seguidas.' },
      }),
    );

    expect(store.status()).toBe('error');
    expect(store.error()).toBe('Hizo demasiadas consultas seguidas.');
  });

  it('shows a calm generic message for an error event and the server text only for known codes', () => {
    store.ask('¿Algo?');
    api.calls[0].subscriber.next({ type: 'error', code: 'internal_error', message: 'x' });
    expect(store.error()).toBe('Ocurrió un error inesperado. Intente nuevamente.');

    store.ask('¿Otra vez?');
    api.calls[1].subscriber.next({ type: 'error', code: 'consultation_busy', message: 'x' });
    expect(store.error()).toContain('Hay muchas consultas en curso');
  });

  it('retries exactly the same question and reset forgets it', () => {
    store.ask('¿Cuándo se cancela?');
    api.calls[0].subscriber.error(new HttpErrorResponse({ status: 0 }));
    expect(store.status()).toBe('error');

    store.retry();

    expect(api.calls[1].question).toBe('¿Cuándo se cancela?');
    expect(store.status()).toBe('streaming');
    store.reset();
    store.retry();
    expect(api.calls).toHaveLength(2);
    expect(store.status()).toBe('idle');
  });

  it('shows the sources found so far and then the final ones', () => {
    store.ask('¿Algo?');
    api.calls[0].subscriber.next({ type: 'sources', sources: [SOURCE], redactions: [] });
    expect(store.shownSources()).toHaveLength(1);

    api.calls[0].subscriber.next({ ...ANSWER, sources: [] });

    expect(store.shownSources()).toHaveLength(0); // the final list replaces the provisional one
  });

  // ------------------------------------------------------------------------------- follow-ups (spec 006)
  it('the first question goes alone; a follow-up carries the earlier turns with their conclusions', () => {
    finishTurn('¿Cuándo se cancela la habilitación?', 'Se cancela al incumplir.');
    expect(api.calls[0].request.history).toEqual([]);

    store.ask('¿Y se puede apelar?');

    expect(api.calls[1].request).toEqual({
      question: '¿Y se puede apelar?',
      history: [
        { question: '¿Cuándo se cancela la habilitación?', conclusion: 'Se cancela al incumplir.' },
      ],
      standalone: false,
    });
    expect(store.followUp()).toBe(true);
  });

  it('sends only the last three turns, each with the complete question it was answered with', () => {
    for (const n of [1, 2, 3, 4]) finishTurn(`¿Pregunta ${n}?`);
    api.calls.at(-1)!.subscriber.next(answered('¿y?', 'C.', '¿Pregunta completa 4?')); // ignored: already done

    store.ask('¿Y otra?');

    expect(api.calls.at(-1)!.request.history?.map((t) => t.question)).toEqual([
      '¿Pregunta 2?',
      '¿Pregunta 3?',
      '¿Pregunta 4?',
    ]);
    expect(store.beyondContext()).toBe(true);
  });

  it('an abstention goes back as a question without a conclusion', () => {
    store.ask('¿Algo?');
    api.calls[0].subscriber.next({
      ...ANSWER,
      type: 'abstention',
      outcome: 'abstention',
      answer: null,
      abstention: { reason: 'out_of_scope', message: 'Fuera.', missing_information: null },
      question: { asked: '¿Algo?', used: '¿Algo?', mode: 'original', cause: null },
    });

    store.ask('¿Y?');

    expect(api.calls[1].request.history).toEqual([{ question: '¿Algo?', conclusion: null }]);
  });

  it('a corrected question is marked to be used as written, but only when there is a conversation', () => {
    store.ask('¿Sola?', { standalone: true });
    expect(api.calls[0].request.standalone).toBe(false);
    api.calls[0].subscriber.next(answered('¿Sola?', 'C.'));

    store.ask('¿Corregida y completa?', { standalone: true });

    expect(api.calls[1].request.standalone).toBe(true);
  });

  it('keeps how the follow-up in flight was understood until it finishes', () => {
    finishTurn('¿Primera?');
    store.ask('¿Y?');
    api.calls[1].subscriber.next({
      type: 'understanding',
      question: '¿Completa?',
      mode: 'reformulated',
      cause: null,
    });

    expect(store.understood()?.question).toBe('¿Completa?');
  });

  it('every finished turn is saved masked, as the server returned it, and an error is not a turn', () => {
    store.ask('Mi DNI es 45678912, ¿cuándo se cancela?');
    api.calls[0].subscriber.next({
      ...answered('Mi DNI es [DNI], ¿cuándo se cancela?', 'C.'),
    });
    store.ask('¿Y?');
    api.calls[1].subscriber.next({ type: 'error', code: 'internal_error', message: 'x' });

    expect(storage.saved).toHaveLength(1);
    expect(storage.saved[0].asked).toBe('Mi DNI es [DNI], ¿cuándo se cancela?');
    expect(JSON.stringify(storage.saved)).not.toContain('45678912');
  });

  it('retry repeats the same question with the same conversation', () => {
    finishTurn('¿Primera?');
    store.ask('¿Y?');
    api.calls[1].subscriber.error(new HttpErrorResponse({ status: 0 }));

    store.retry();

    expect(api.calls[2].request).toEqual(api.calls[1].request);
  });

  it('a new conversation forgets every turn, here and in the tab', () => {
    finishTurn('¿Primera?');

    store.newConversation();
    store.ask('¿Otra?');

    expect(store.turns()).toEqual([]);
    expect(storage.cleared).toBe(1);
    expect(api.calls.at(-1)!.request.history).toEqual([]);
  });

  it('a reload finds the turns of the tab and keeps numbering them', () => {
    finishTurn('¿Primera?');
    const reloaded = TestBed.runInInjectionContext(() => new ConsultationStore());

    expect(reloaded.turns().map((t) => t.asked)).toEqual(['¿Primera?']);
  });

  // ------------------------------------------------------------------------------------- votes (spec 006)
  function votable(): number {
    store.ask('¿Algo?');
    api.calls.at(-1)!.subscriber.next({
      ...answered('¿Algo?', 'C.'),
      feedback: { receipt: 'RECIBO.FIRMA', expires_at: '2026-12-05T15:00:00Z' },
    });
    return store.turns().at(-1)!.id;
  }

  it('a vote sends the receipt of the result and only codes, and is kept with the turn', () => {
    const id = votable();

    store.vote(id, 'down', 'incomplete');
    expect(store.turns()[0].vote?.status).toBe('sending');
    feedback.replies[0].next({ rating: 'down', reason: 'incomplete', changeable_until: 'x' });

    expect(feedback.sent).toEqual([
      { receipt: 'RECIBO.FIRMA', rating: 'down', reason: 'incomplete' },
    ]);
    expect(store.turns()[0].vote).toEqual({ rating: 'down', reason: 'incomplete', status: 'sent' });
    expect(storage.saved[0].vote?.status).toBe('sent');
  });

  it('a thumbs up never carries a reason; a failed vote says so and an expired one stops', () => {
    const id = votable();

    store.vote(id, 'up', 'other');
    expect(feedback.sent[0].reason).toBeNull();
    feedback.replies[0].error(new HttpErrorResponse({ status: 0 }));
    expect(store.turns()[0].vote?.status).toBe('failed');

    store.vote(id, 'up');
    feedback.replies[1].error(
      new HttpErrorResponse({ status: 422, error: { code: 'receipt_expired' } }),
    );
    store.vote(id, 'down', 'other');

    expect(store.turns()[0].vote?.status).toBe('expired');
    expect(feedback.sent).toHaveLength(2); // nothing more is sent for an expired result
  });

  it('a result without a receipt cannot be voted', () => {
    finishTurn('¿Sin recibo?');

    store.vote(store.turns()[0].id, 'up');

    expect(feedback.sent).toEqual([]);
  });
});
