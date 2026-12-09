import { ComponentFixture, TestBed } from '@angular/core/testing';
import { By, Title } from '@angular/platform-browser';
import { provideRouter } from '@angular/router';
import { Observable, Subscriber } from 'rxjs';

import { AnswerEvent, ConsultationEvent, ConsultationRequest } from '../../../core/api/models';
import { ConsultationApi } from '../data-access/consultation-api';
import { abstention, ANSWER, SOURCE } from '../testing';
import { AbstentionNotice } from '../ui/abstention-notice/abstention-notice';
import { ConsultationPage } from './consultation-page';

interface Call {
  readonly question: string;
  readonly request: ConsultationRequest;
  readonly subscriber: Subscriber<ConsultationEvent>;
  cancelled: boolean;
}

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

describe('ConsultationPage', () => {
  let fixture: ComponentFixture<ConsultationPage>;
  let api: FakeApi;
  const page = () => fixture.nativeElement as HTMLElement;

  beforeEach(() => {
    sessionStorage.clear(); // the conversation of the tab: every test starts a new one
    api = new FakeApi();
    TestBed.configureTestingModule({
      providers: [provideRouter([]), { provide: ConsultationApi, useValue: api }],
    });
    fixture = TestBed.createComponent(ConsultationPage);
    fixture.detectChanges();
    document.body.append(page());
  });

  afterEach(() => page().remove());

  async function type(text: string): Promise<void> {
    const box = page().querySelector('textarea')!;
    box.value = text;
    box.dispatchEvent(new Event('input', { bubbles: true }));
    fixture.detectChanges();
  }

  async function ask(text: string): Promise<Call> {
    await type(text);
    page()
      .querySelector('form')!
      .dispatchEvent(new Event('submit', { cancelable: true }));
    fixture.detectChanges();
    return api.calls[api.calls.length - 1];
  }

  async function settle(): Promise<void> {
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
  }

  it('sends nothing while the person types: only an explicit submit asks', async () => {
    for (const typed of ['mi', 'mi vecino', 'mi vecino Pedro DNI 45678912']) await type(typed);

    expect(api.calls).toHaveLength(0);
    expect(page().textContent).toContain('caracteres restantes');
  });

  it('tells the person what is hidden, that names are not, and that nothing is kept', () => {
    const text = page().textContent ?? '';

    expect(text).toContain('Se ocultan DNI, RUC, teléfonos, correos y placas');
    expect(text).toContain('no los nombres');
    expect(text).toContain('no se guardan');
  });

  it('does not ask for an empty question and disables the button while one is in flight', async () => {
    await type('   ');
    expect(page().querySelector<HTMLButtonElement>('button[type="submit"]')!.disabled).toBe(true);

    await ask('¿Cuándo se cancela?');
    expect(page().querySelector<HTMLButtonElement>('button[type="submit"]')!.disabled).toBe(true);
    expect(api.calls).toHaveLength(1);
  });

  it('offers examples only before anything is typed, and an example fills the box', async () => {
    const example = page().querySelector<HTMLButtonElement>('.example')!;

    example.click();
    fixture.detectChanges();

    expect(page().querySelector('textarea')!.value).toContain('¿Cuándo se cancela la habilitación');
    expect(page().querySelector('.examples')).toBeNull();
    expect(api.calls).toHaveLength(0); // choosing an example does not send it either
  });

  it('shows the stages, then the sources as soon as they arrive, before any text is written', async () => {
    const call = await ask('¿Cuándo se cancela?');

    call.subscriber.next({ type: 'stage', stage: 'searching' });
    call.subscriber.next({ type: 'sources', sources: [SOURCE], redactions: [] });
    await settle();

    expect(page().querySelector('[aria-live="polite"]')?.textContent?.trim()).toBe(
      'Buscando en las normas',
    );
    expect(page().querySelector('drtc-sources-list')?.textContent).toContain(
      'D.S. N.° 017-2009-MTC, art. 70',
    );
    expect(page().textContent).toContain('todavía no las respalda');
    expect(page().querySelector('drtc-answer-card')).toBeNull();
    expect(page().querySelector('.result')?.getAttribute('aria-busy')).toBe('true');
  });

  it('shows the answer, the demo badge and what was hidden, and moves the focus to the result heading', async () => {
    const call = await ask('¿Cuándo se cancela? DNI 45678912');

    call.subscriber.next({ type: 'stage', stage: 'validating' });
    call.subscriber.next(ANSWER);
    call.subscriber.complete();
    await settle();

    expect(page().querySelector('drtc-answer-card h2')?.textContent).toBe('Respuesta');
    expect(page().textContent).toContain('Modo demostración');
    expect(page().textContent).toContain('Se ocultó 1 dato personal (DNI)');
    expect(page().querySelector('drtc-stage-progress')).toBeNull(); // the progress gives way to the result
    expect(document.activeElement).toBe(page().querySelector('drtc-answer-card h2'));
    expect(page().querySelector('.result')?.getAttribute('aria-busy')).toBe('false');
  });

  it('shows an abstention with its title, moves the focus there and says the title of the page', async () => {
    const call = await ask('¿Algo fuera del tema?');

    call.subscriber.next(abstention('out_of_scope', 'Las tres normas no tratan este tema.'));
    call.subscriber.complete();
    await settle();

    expect(page().querySelector('drtc-abstention-notice h2')?.textContent).toBe(
      'Fuera del alcance de las normas cargadas',
    );
    expect(document.activeElement).toBe(page().querySelector('drtc-abstention-notice h2'));
    const title = TestBed.inject(Title).getTitle();
    expect(title).toBe('Sin respuesta · Consultas · DRTC Puno');
    expect(title).not.toContain('Algo fuera');
  });

  it('turns a failure into a calm alert with a retry that asks the same question again', async () => {
    const call = await ask('¿Cuándo se cancela?');

    call.subscriber.next({ type: 'error', code: 'internal_error', message: 'x' });
    await settle();

    expect(page().querySelector('[role="alert"]')?.textContent).toContain('error inesperado');
    page().querySelector<HTMLButtonElement>('[role="alert"] button')!.click();
    expect(api.calls[1].question).toBe('¿Cuándo se cancela?');
  });

  it('retries from an abstention that can be retried', async () => {
    const call = await ask('¿Cuándo se cancela?');
    call.subscriber.next(abstention('provider_failed'));
    call.subscriber.complete();
    await settle();

    [...page().querySelectorAll('button')]
      .find((b) => b.textContent?.includes('Reintentar'))!
      .click();

    expect(api.calls).toHaveLength(2);
  });

  /** What «Buscar en el texto» would carry over to the search page. */
  const handedOver = () =>
    (
      fixture.debugElement.query(By.directive(AbstentionNotice))
        .componentInstance as AbstentionNotice
    ).question();

  it('hands the asked question to the search, even if the box was edited afterwards', async () => {
    const call = await ask('¿Qué regula la norma?');
    call.subscriber.next(abstention('out_of_scope'));
    call.subscriber.complete();
    await settle();
    await type('Mi DNI es 45678912'); // typed afterwards and never sent to be masked

    expect(handedOver()).toBe('¿Qué regula la norma?');
  });

  it('carries nothing over when the question had personal data: the search does not mask it', async () => {
    const call = await ask('Mi DNI es 45678912, ¿qué regula la norma?');
    call.subscriber.next({
      ...abstention('out_of_scope'),
      redactions: [{ kind: 'dni', count: 1 }],
    });
    call.subscriber.complete();
    await settle();

    expect(handedOver()).toBe('');
  });

  it('counts the 600 characters of the limit and passes it to the box', async () => {
    await type('a'.repeat(100));

    expect(page().textContent).toContain('500 caracteres restantes');
    expect(page().querySelector('textarea')!.getAttribute('maxlength')).toBe('600');
  });

  it('puts the page title back to the plain one while there is no result', () => {
    expect(TestBed.inject(Title).getTitle()).toBe('Consultas · DRTC Puno');
  });

  // ------------------------------------------------------------------------------- follow-ups (spec 006)
  function answered(asked: string, used: string, mode: 'original' | 'reformulated'): AnswerEvent {
    return { ...ANSWER, redactions: [], question: { asked, used, mode, cause: null } };
  }

  async function finish(text: string, used = text, mode: 'original' | 'reformulated' = 'original') {
    const call = await ask(text);
    call.subscriber.next(answered(text, used, mode));
    call.subscriber.complete();
    await settle();
    return call;
  }

  it('keeps each answer in the conversation and sends the next question with it', async () => {
    await finish('¿Cuándo se cancela la habilitación?');
    const follow = await ask('¿Y se puede apelar?');

    expect(page().querySelectorAll('.thread > li')).toHaveLength(1);
    expect(page().querySelector('.thread .asked')?.textContent).toContain(
      '¿Cuándo se cancela la habilitación?',
    );
    expect(follow.request.history?.[0].question).toBe('¿Cuándo se cancela la habilitación?');
    expect(page().querySelector('textarea')!.value).toBe(''); // ready for the next question
    expect(page().querySelector('label')?.textContent).toContain('Su siguiente pregunta');
  });

  it('says how a follow-up was understood, while it runs and in the conversation', async () => {
    await finish('¿Cuándo se cancela?');
    const call = await ask('¿Y se puede apelar?');
    call.subscriber.next({ type: 'stage', stage: 'understanding' });
    call.subscriber.next({
      type: 'understanding',
      question: '¿Se puede apelar la cancelación?',
      mode: 'reformulated',
      cause: null,
    });
    await settle();

    expect(page().querySelector('[aria-live="polite"]')?.textContent).toContain('seguimiento');
    expect(page().querySelector('.result drtc-understood-note')?.textContent).toContain(
      'Entendí su pregunta como: ¿Se puede apelar la cancelación?',
    );
    expect(page().querySelector('.result drtc-understood-note button')).toBeNull(); // not while it runs

    call.subscriber.next(
      answered('¿Y se puede apelar?', '¿Se puede apelar la cancelación?', 'reformulated'),
    );
    call.subscriber.complete();
    await settle();

    expect(page().querySelectorAll('.thread drtc-understood-note button')).toHaveLength(1);
  });

  it('a correction goes to the box and is sent to be used as written', async () => {
    await finish('¿Cuándo se cancela?');
    await finish('¿Y se puede apelar?', '¿Se puede apelar la cancelación?', 'reformulated');

    page().querySelector<HTMLButtonElement>('.thread drtc-understood-note button')!.click();
    fixture.detectChanges();
    expect(page().querySelector('textarea')!.value).toBe('¿Se puede apelar la cancelación?');
    expect(document.activeElement).toBe(page().querySelector('textarea'));
    expect(page().textContent).toContain('Se usará tal como la escriba');

    page()
      .querySelector('form')!
      .dispatchEvent(new Event('submit', { cancelable: true }));

    expect(api.calls.at(-1)!.request.standalone).toBe(true);
  });

  it('a reload keeps the conversation; «Nueva conversación» forgets it', async () => {
    await finish('¿Cuándo se cancela?');
    const reloaded = TestBed.createComponent(ConsultationPage);
    reloaded.detectChanges();

    expect((reloaded.nativeElement as HTMLElement).querySelectorAll('.thread > li')).toHaveLength(
      1,
    );

    [...page().querySelectorAll('button')]
      .find((b) => b.textContent?.includes('Nueva conversación'))!
      .click();
    fixture.detectChanges();

    expect(page().querySelector('.thread')).toBeNull();
    expect(sessionStorage.getItem('drtc-chatbot.conversation')).toBeNull();
    expect(page().querySelector('.examples')).not.toBeNull();
  });

  it('says that only the last three consultations are used once there are more', async () => {
    for (const n of [1, 2, 3, 4]) await finish(`¿Pregunta ${n}?`);

    expect(page().textContent).toContain('se usan solo las 3 consultas más recientes');
    expect(api.calls.at(-1)!.request.history).toHaveLength(3);
  });

  it('tells the person that a follow-up also sends the earlier questions and that the server keeps nothing', () => {
    const text = page().textContent ?? '';

    expect(text).toContain('también van las preguntas anteriores y sus conclusiones');
    expect(text).toContain('se borra al cerrarla');
  });
});
