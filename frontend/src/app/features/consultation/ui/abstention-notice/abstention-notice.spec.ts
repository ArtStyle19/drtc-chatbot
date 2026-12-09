import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';

import { AbstentionReason } from '../../../../core/api/models';
import { abstention, SOURCE } from '../../testing';
import { AbstentionNotice } from './abstention-notice';

const REASONS: readonly [AbstentionReason, string, boolean][] = [
  ['out_of_scope', 'Fuera del alcance de las normas cargadas', false],
  ['insufficient_evidence', 'No hay disposiciones que respalden una respuesta', false],
  ['unsupported_claims', 'No se pudo comprobar la respuesta', false],
  ['search_degraded', 'La búsqueda por significado no está disponible', true],
  ['provider_failed', 'El servicio de respuestas no está disponible', true],
];

describe('AbstentionNotice', () => {
  function render(reason: AbstentionReason, sources = [{ ...SOURCE, role: 'related' as const }]) {
    TestBed.configureTestingModule({ providers: [provideRouter([])] });
    const fixture = TestBed.createComponent(AbstentionNotice);
    fixture.componentRef.setInput(
      'abstention',
      abstention(reason, 'Texto de la causa.').abstention,
    );
    fixture.componentRef.setInput('sources', sources);
    fixture.componentRef.setInput('question', '¿Cuándo se cancela?');
    fixture.detectChanges();
    return fixture;
  }

  it.each(REASONS)('%s has its own title and message', (reason, title) => {
    const element = render(reason).nativeElement as HTMLElement;

    expect(element.querySelector('h2')?.textContent).toBe(title);
    expect(element.textContent).toContain('Texto de la causa.');
  });

  it.each(REASONS)(
    '%s shows the sources found and a retry only when trying again can help',
    (reason, _title, degraded) => {
      const element = render(reason).nativeElement as HTMLElement;

      expect(element.textContent?.includes('no respaldan una respuesta')).toBe(degraded);
      expect(!!element.querySelector('drtc-citation-chip')).toBe(degraded);
      expect(
        [...element.querySelectorAll('button')].some((b) => b.textContent?.includes('Reintentar')),
      ).toBe(degraded);
    },
  );

  it('asks again when the person presses «Reintentar»', () => {
    const fixture = render('provider_failed');
    const retried = vi.fn();
    fixture.componentInstance.retried.subscribe(retried);

    [...(fixture.nativeElement as HTMLElement).querySelectorAll('button')]
      .find((b) => b.textContent?.includes('Reintentar'))!
      .click();

    expect(retried).toHaveBeenCalledOnce();
  });

  it('links to the search WITHOUT the question in the address', () => {
    const link = (render('out_of_scope').nativeElement as HTMLElement).querySelector('a.search')!;

    expect(link.getAttribute('href')).toBe('/buscar');
  });

  it('shows what is missing when the model says so', () => {
    TestBed.configureTestingModule({ providers: [provideRouter([])] });
    const fixture = TestBed.createComponent(AbstentionNotice);
    fixture.componentRef.setInput('abstention', {
      reason: 'insufficient_evidence',
      message: 'Sin respaldo.',
      missing_information: 'El tipo de vehículo',
    });
    fixture.detectChanges();

    expect((fixture.nativeElement as HTMLElement).textContent).toContain(
      'Qué falta: El tipo de vehículo',
    );
  });
});
