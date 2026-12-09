import { HttpErrorResponse } from '@angular/common/http';
import { TestBed } from '@angular/core/testing';
import { Observable, Subscriber } from 'rxjs';

import { AnswerEvent, ConsultationEvent } from '../../../core/api/models';
import { ConsultationApi } from './consultation-api';
import { ConsultationStore } from './consultation.store';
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
  readonly subscriber: Subscriber<ConsultationEvent>;
  cancelled: boolean;
}

/** A server we can talk for: every call is a stream we feed by hand and whose cancellation we can see. */
class FakeApi {
  readonly calls: Call[] = [];

  stream(question: string): Observable<ConsultationEvent> {
    return new Observable<ConsultationEvent>((subscriber) => {
      const call: Call = { question, subscriber, cancelled: false };
      this.calls.push(call);
      return () => (call.cancelled = true);
    });
  }
}

describe('ConsultationStore', () => {
  let api: FakeApi;
  let store: InstanceType<typeof ConsultationStore>;

  beforeEach(() => {
    api = new FakeApi();
    TestBed.configureTestingModule({
      providers: [ConsultationStore, { provide: ConsultationApi, useValue: api }],
    });
    store = TestBed.inject(ConsultationStore);
  });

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
});
