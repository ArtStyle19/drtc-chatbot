import { HttpEventType } from '@angular/common/http';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';

import { ConsultationEvent } from '../../../core/api/models';
import { ConsultationApi, toConsultationEvent } from './consultation-api';

const STAGE = 'data: {"type":"stage","stage":"drafting"}\n\n';
const SOURCES = 'data: {"type":"sources","sources":[],"redactions":[]}\n\n';

describe('ConsultationApi.stream', () => {
  let http: HttpTestingController;
  let api: ConsultationApi;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    api = TestBed.inject(ConsultationApi);
  });

  function collect(question = '¿Cuándo se cancela?') {
    const events: ConsultationEvent[] = [];
    const state = { done: false, error: null as unknown };
    const subscription = api.stream({ question, standalone: false }).subscribe({
      next: (event) => events.push(event),
      error: (error: unknown) => (state.error = error),
      complete: () => (state.done = true),
    });
    return { events, state, subscription };
  }

  it('posts the question in the body, asking for progress and a text response', () => {
    collect('¿Cuándo se cancela? DNI 45678912');

    const request = http.expectOne('/api/v1/consultations/stream');
    expect(request.request.method).toBe('POST');
    expect(request.request.body).toEqual({
      question: '¿Cuándo se cancela? DNI 45678912',
      standalone: false,
    });
    expect(request.request.reportDownloadProgress).toBe(true);
    expect(request.request.responseType).toBe('text');
    expect(request.request.urlWithParams).not.toContain('45678912');
  });

  it('sends the earlier turns of a follow-up in the body too', () => {
    const history = [
      { question: '¿Cuándo se cancela la habilitación?', conclusion: 'Se cancela.' },
    ];
    api.stream({ question: '¿Y se puede apelar?', history, standalone: false }).subscribe();

    const request = http.expectOne('/api/v1/consultations/stream');
    expect(request.request.body).toEqual({
      question: '¿Y se puede apelar?',
      history,
      standalone: false,
    });
  });

  it('understands the event that says how a follow-up was understood', () => {
    expect(
      toConsultationEvent(
        '{"type":"understanding","question":"¿Completa?","mode":"reformulated","cause":null}',
      ),
    ).toEqual({ type: 'understanding', question: '¿Completa?', mode: 'reformulated', cause: null });
  });

  it('emits every event once, as soon as its text has arrived, from a growing partialText', () => {
    const { events } = collect();
    const request = http.expectOne('/api/v1/consultations/stream');

    request.event({
      type: HttpEventType.DownloadProgress,
      loaded: STAGE.length - 10,
      partialText: STAGE.slice(0, -10),
    });
    expect(events).toEqual([]); // half an event is nothing yet
    request.event({
      type: HttpEventType.DownloadProgress,
      loaded: STAGE.length,
      partialText: STAGE,
    });
    expect(events).toEqual([{ type: 'stage', stage: 'drafting' }]);
    request.event({
      type: HttpEventType.DownloadProgress,
      loaded: STAGE.length + SOURCES.length,
      partialText: STAGE + SOURCES,
    });
    expect(events.map((event) => event.type)).toEqual(['stage', 'sources']);
  });

  it('does not repeat events when the final response carries the whole body again', () => {
    const { events, state } = collect();
    const request = http.expectOne('/api/v1/consultations/stream');
    request.event({
      type: HttpEventType.DownloadProgress,
      loaded: STAGE.length,
      partialText: STAGE,
    });

    request.flush(STAGE + SOURCES);

    expect(events.map((event) => event.type)).toEqual(['stage', 'sources']);
    expect(state.done).toBe(true);
  });

  it('delivers everything from the final response when no progress arrived at all', () => {
    const { events } = collect();

    http.expectOne('/api/v1/consultations/stream').flush(STAGE + SOURCES);

    expect(events.map((event) => event.type)).toEqual(['stage', 'sources']);
  });

  it('skips lines that are not events of ours instead of showing or failing on them', () => {
    const { events } = collect();

    http
      .expectOne('/api/v1/consultations/stream')
      .flush(`: keep-alive\n\ndata: not json\n\ndata: {"type":"mystery"}\n\n${STAGE}`);

    expect(events).toEqual([{ type: 'stage', stage: 'drafting' }]);
  });

  it('turns a refusal before the stream opens (422, 429) into an ordinary http error', () => {
    const { events, state } = collect();

    http
      .expectOne('/api/v1/consultations/stream')
      .flush({ code: 'rate_limited' }, { status: 429, statusText: 'Too Many Requests' });

    expect(events).toEqual([]);
    expect((state.error as { status: number }).status).toBe(429);
  });

  it('aborts the request when the subscriber leaves, so the server stops paying the provider', () => {
    const { subscription } = collect();
    const request = http.expectOne('/api/v1/consultations/stream');

    subscription.unsubscribe();

    expect(request.cancelled).toBe(true);
  });

  it('recognises only the five event types', () => {
    expect(toConsultationEvent('{"type":"answer"}')?.type).toBe('answer');
    expect(toConsultationEvent('{"type":"abstention"}')?.type).toBe('abstention');
    expect(toConsultationEvent('{"type":"error"}')?.type).toBe('error');
    expect(toConsultationEvent('{"type":"nope"}')).toBeNull();
    expect(toConsultationEvent('null')).toBeNull();
    expect(toConsultationEvent('')).toBeNull();
    expect(toConsultationEvent('[1]')).toBeNull();
  });
});
