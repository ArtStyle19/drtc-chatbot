import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';

import { ANSWER, SOURCE } from '../../testing';
import { AnswerCard } from './answer-card';

describe('AnswerCard', () => {
  function render(answer = ANSWER.answer!) {
    TestBed.configureTestingModule({ providers: [provideRouter([])] });
    const fixture = TestBed.createComponent(AnswerCard);
    fixture.componentRef.setInput('answer', answer);
    fixture.componentRef.setInput('sources', [SOURCE]);
    fixture.detectChanges();
    return fixture;
  }

  it('lays the dictamen out in sections and leaves out the empty ones', () => {
    const element = render().nativeElement as HTMLElement;

    const headings = [...element.querySelectorAll('h3')].map((h) => h.textContent?.trim());
    expect(headings).toEqual(['Conclusión', 'Análisis', 'Fuentes']);
    expect(element.querySelector('h2')?.textContent).toBe('Respuesta');
  });

  it('puts the literal quote next to each paraphrase with the server citation, never the identifier', () => {
    const element = render().nativeElement as HTMLElement;

    expect(element.querySelector('q')?.textContent).toBe('se cancela por el incumplimiento');
    const text = element.textContent ?? '';
    expect(text).toContain('D.S. N.° 017-2009-MTC, art. 70 · RENAT');
    expect(text).not.toMatch(/\bE1\b/);
  });

  it('says in words what kind of statement each one is', () => {
    const kinds = [...(render().nativeElement as HTMLElement).querySelectorAll('.kind')].map((k) =>
      k.textContent?.trim(),
    );

    expect(kinds).toEqual(['Norma', 'Recomendación']);
  });

  it('shows the evidence it rests on, the server sentence about validity and the omitted claims', () => {
    const text = (render().nativeElement as HTMLElement).textContent ?? '';

    expect(text).toContain('1 disposición citada · 0 verificadas como vigentes');
    expect(text).toContain('no se presenta como vigente');
    expect(text).toContain('Se omitieron 2 afirmaciones que no se pudieron respaldar');
    expect(text).toContain('Herramienta orientativa');
  });

  it('never shows a confidence figure of the model', () => {
    const text = (render().nativeElement as HTMLElement).textContent ?? '';

    expect(text).not.toMatch(/\d\s?%/);
    expect(text.toLowerCase()).not.toContain('confianza');
  });

  it('speaks in the singular for one omitted claim and for one verified provision', () => {
    const answer = {
      ...ANSWER.answer!,
      omitted_claims: 1,
      evidence_state: { cited: 1, verified_current: 1, unverified: 0 },
    };

    const text = (render(answer).nativeElement as HTMLElement).textContent ?? '';

    expect(text).toContain('Se omitió 1 afirmación que no se pudo respaldar');
    expect(text).toContain('1 disposición citada · 1 verificada como vigente');
  });

  it('moves the focus to its heading when asked', () => {
    const fixture = render();
    document.body.append(fixture.nativeElement);

    fixture.componentInstance.focus();

    expect(document.activeElement).toBe((fixture.nativeElement as HTMLElement).querySelector('h2'));
    fixture.nativeElement.remove();
  });
});
