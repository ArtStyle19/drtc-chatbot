import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';

import { Consultation, ConsultationSource } from '../../../core/api/models';
import { ConsultationPage } from './consultation-page';

const SOURCE: ConsultationSource = {
  id: 'E1',
  citation: 'D.S. N.° 017-2009-MTC, art. 70',
  instrument_id: 'ds-017-2009-mtc',
  instrument_short_name: 'RENAT',
  version_id: 'ds-017-2009-mtc@2017-01',
  edition_label: 'Edición 2017',
  verification_status: 'unverified',
  may_be_presented_as_current: false,
  path: 'articulo:70',
  unit_path: 'articulo:70',
  page_start: 41,
  page_end: 41,
  review_warnings: [],
  role: 'support',
};

const ANSWER: Consultation = {
  outcome: 'answer',
  request_id: 'abc',
  redactions: [{ kind: 'dni', count: 1 }],
  sources: [SOURCE],
  answer: {
    sections: {
      conclusion: [
        {
          text: 'La habilitación se cancela por incumplir las condiciones técnicas.',
          kind: 'rule',
          citations: [{ source_id: 'E1', quote: 'se cancela por el incumplimiento' }],
        },
      ],
      legal_basis: [],
      analysis: [],
      exceptions_and_limits: [],
    },
    omitted_claims: 2,
    validity_statement: 'Las ediciones citadas no están verificadas: no se presenta como vigente.',
    evidence_state: { cited: 1, verified_current: 0, unverified: 1 },
    disclaimer: 'Herramienta orientativa: no constituye opinión legal oficial de la DRTC Puno.',
  },
  abstention: null,
  generator: { provider: 'fake', model: 'extractive-demo', demo: true },
};

const ABSTENTION: Consultation = {
  outcome: 'abstention',
  request_id: 'abc',
  redactions: [],
  sources: [{ ...SOURCE, role: 'related' }],
  answer: null,
  abstention: {
    reason: 'provider_failed',
    message: 'El servicio que redacta las respuestas no está disponible ahora.',
    missing_information: null,
  },
  generator: { provider: 'none', model: '', demo: false },
};

describe('ConsultationPage', () => {
  let fixture: ComponentFixture<ConsultationPage>;
  let http: HttpTestingController;
  const page = () => fixture.nativeElement as HTMLElement;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(ConsultationPage);
    fixture.detectChanges();
  });

  async function ask(text: string): Promise<void> {
    const box = page().querySelector('textarea')!;
    box.value = text;
    box.dispatchEvent(new Event('input', { bubbles: true }));
    fixture.detectChanges();
    page()
      .querySelector('form')!
      .dispatchEvent(new Event('submit', { cancelable: true }));
    fixture.detectChanges();
    await fixture.whenStable();
  }

  it('sends nothing while the person types: only an explicit submit asks', async () => {
    const box = page().querySelector('textarea')!;
    for (const typed of ['mi', 'mi vecino', 'mi vecino Pedro DNI 45678912']) {
      box.value = typed;
      box.dispatchEvent(new Event('input', { bubbles: true }));
    }
    fixture.detectChanges();

    http.expectNone(() => true);
    expect(page().textContent).toContain('caracteres restantes');
  });

  it('posts the question in the body, never in the address', async () => {
    await ask('¿Cuándo se cancela la habilitación? DNI 45678912');

    const request = http.expectOne('/api/v1/consultations');
    expect(request.request.method).toBe('POST');
    expect(request.request.body).toEqual({
      question: '¿Cuándo se cancela la habilitación? DNI 45678912',
    });
    expect(request.request.urlWithParams).not.toContain('45678912');
    request.flush(ANSWER);
  });

  it('shows the answer with the quote next to the server citation and says what was left out', async () => {
    await ask('¿Cuándo se cancela?');
    http.expectOne('/api/v1/consultations').flush(ANSWER);
    fixture.detectChanges();

    const text = page().textContent ?? '';
    expect(page().querySelector('h2')?.textContent).toContain('Respuesta');
    expect(text).toContain('Conclusión');
    expect(page().querySelector('q')?.textContent).toBe('se cancela por el incumplimiento');
    expect(text).toContain('D.S. N.° 017-2009-MTC, art. 70');
    expect(text).not.toContain('E1'); // the person sees the citation, never the identifier
    expect(text).toContain('Se omitieron 2 afirmaciones');
    expect(text).toContain('no se presenta como vigente');
    expect(text).toContain('1 disposiciones citadas · 0 verificadas como vigentes');
    expect(text).toContain('Modo demostración');
    expect(text).toContain('Se ocultaron datos personales: 1 DNI');
  });

  it('shows an abstention with its own title and the sources as not backing anything', async () => {
    await ask('¿Algo?');
    http.expectOne('/api/v1/consultations').flush(ABSTENTION);
    fixture.detectChanges();

    expect(page().querySelector('h2')?.textContent).toContain(
      'El servicio de respuestas no está disponible',
    );
    expect(page().textContent).toContain('no respaldan una respuesta');
    expect(page().textContent).toContain('D.S. N.° 017-2009-MTC, art. 70');
    expect(page().textContent).not.toContain('Respuesta\n');
    expect(page().querySelector('a[href="/buscar"]')).not.toBeNull();
  });

  it('turns a failure into a calm message with a retry that asks again', async () => {
    await ask('¿Algo?');
    http
      .expectOne('/api/v1/consultations')
      .flush(
        { code: 'rate_limited', detail: 'Hizo demasiadas consultas seguidas.', status: 429 },
        { status: 429, statusText: 'Too Many Requests' },
      );
    fixture.detectChanges();

    expect(page().querySelector('[role="alert"]')?.textContent).toContain('demasiadas consultas');
    (page().querySelector('[role="alert"] button') as HTMLButtonElement).click();
    http.expectOne('/api/v1/consultations').flush(ANSWER);
  });

  it('does not ask for an empty question', async () => {
    await ask('   ');

    http.expectNone('/api/v1/consultations');
    expect(page().querySelector<HTMLButtonElement>('button[type="submit"]')?.disabled).toBe(true);
  });
});
