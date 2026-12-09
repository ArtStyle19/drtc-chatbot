import { Clipboard } from '@angular/cdk/clipboard';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';

import { SOURCE } from '../../testing';
import { CitationChip, pageLabel } from './citation-chip';

describe('CitationChip', () => {
  function render(source = SOURCE) {
    TestBed.configureTestingModule({ providers: [provideRouter([])] });
    const fixture = TestBed.createComponent(CitationChip);
    fixture.componentRef.setInput('source', source);
    fixture.detectChanges();
    return fixture;
  }

  it('shows the citation the server wrote, its page and a link to the exact passage in the reader', () => {
    const element = render().nativeElement as HTMLElement;

    expect(element.textContent).toContain('D.S. N.° 017-2009-MTC, art. 70');
    expect(element.textContent).toContain('p. 41');
    expect(element.textContent).not.toContain('E1');
    const link = element.querySelector('a')!;
    const url = new URL(link.getAttribute('href')!, 'http://app.test');
    expect(url.pathname).toBe('/biblioteca/ds-017-2009-mtc');
    expect(url.searchParams.get('p')).toBe('articulo:70');
    expect(url.searchParams.get('v')).toBe('ds-017-2009-mtc@2017-01');
  });

  it('never shows an unverified text as current: the seal says so in words', () => {
    const element = render().nativeElement as HTMLElement;

    expect(element.querySelector('drtc-validity-seal')?.textContent).toContain('No verificado');
  });

  it('copies the formal citation, which says the edition and that it is not verified', () => {
    const fixture = render();
    const copy = vi.spyOn(TestBed.inject(Clipboard), 'copy').mockReturnValue(true);
    const element = fixture.nativeElement as HTMLElement;
    const button = (label: string) =>
      [...element.querySelectorAll('button')].find((b) => b.textContent?.includes(label))!;

    button('Copiar cita').click();
    fixture.detectChanges();
    expect(copy).toHaveBeenLastCalledWith(SOURCE.citation_formal);
    expect(element.textContent).toContain('Cita copiada');

    button('Cita breve').click();
    expect(copy).toHaveBeenLastCalledWith('D.S. N.° 017-2009-MTC, art. 70');
  });

  it('writes out what a review warning means and ignores flags it does not know', () => {
    const element = render({ ...SOURCE, review_warnings: ['annex_table_unstructured', 'x'] })
      .nativeElement as HTMLElement;

    const notes = [...element.querySelectorAll('[role="note"]')].map((n) => n.textContent);
    expect(notes).toHaveLength(1);
    expect(notes[0]).toContain('tabla de un anexo sin estructurar');
  });

  it('writes pages as a person does', () => {
    expect(pageLabel(4, 4)).toBe('p. 4');
    expect(pageLabel(4, 5)).toBe('pp. 4–5');
  });
});
