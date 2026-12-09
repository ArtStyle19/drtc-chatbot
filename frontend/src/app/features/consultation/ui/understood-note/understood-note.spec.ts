import { ComponentFixture, TestBed } from '@angular/core/testing';

import { UnderstoodNote } from './understood-note';

describe('UnderstoodNote', () => {
  let fixture: ComponentFixture<UnderstoodNote>;

  function render(mode: string, correctable = true, cause: string | null = null): HTMLElement {
    fixture = TestBed.createComponent(UnderstoodNote);
    fixture.componentRef.setInput('used', '¿Se puede apelar la cancelación?');
    fixture.componentRef.setInput('mode', mode);
    fixture.componentRef.setInput('cause', cause);
    fixture.componentRef.setInput('correctable', correctable);
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  it('says how a rewritten follow-up was understood and lets it be corrected', () => {
    const host = render('reformulated');
    let corrected = '';
    fixture.componentInstance.corrected.subscribe((text) => (corrected = text));

    expect(host.textContent).toContain(
      'Entendí su pregunta como: ¿Se puede apelar la cancelación?',
    );
    host.querySelector('button')!.click();

    expect(corrected).toBe('¿Se puede apelar la cancelación?');
  });

  it('says plainly when it could not rewrite it and searched with both questions', () => {
    const host = render('combined', true, 'timeout');

    expect(host.textContent).toContain('No pude reformular su pregunta a tiempo');
    expect(host.querySelector('button')?.textContent).toContain('Corregir');
  });

  it('says nothing when the question was used as written', () => {
    expect(render('original').textContent!.trim()).toBe('');
    expect(render('corrected').textContent!.trim()).toBe('');
  });

  it('an earlier turn cannot be corrected', () => {
    expect(render('reformulated', false).querySelector('button')).toBeNull();
  });
});
