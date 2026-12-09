import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';

import { SOURCE } from '../../testing';
import { SourcesList } from './sources-list';

describe('SourcesList', () => {
  function render(sources: (typeof SOURCE)[]) {
    TestBed.configureTestingModule({ providers: [provideRouter([])] });
    const fixture = TestBed.createComponent(SourcesList);
    fixture.componentRef.setInput('sources', sources);
    fixture.componentRef.setInput('note', 'Se muestran como referencia.');
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  it('lists every source with its citation as soon as it has them', () => {
    const element = render([SOURCE, { ...SOURCE, id: 'E2', citation: 'Ley N.° 27181, art. 2' }]);

    expect(element.querySelectorAll('drtc-citation-chip')).toHaveLength(2);
    expect(element.textContent).toContain('Ley N.° 27181, art. 2');
    expect(element.textContent).toContain('Se muestran como referencia.');
  });

  it('shows nothing at all when there are no sources', () => {
    expect(render([]).querySelector('section')).toBeNull();
  });
});
