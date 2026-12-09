import { TestBed } from '@angular/core/testing';

import { ConsultationStage } from '../../../../core/api/models';
import { StageProgress } from './stage-progress';

describe('StageProgress', () => {
  function render(stage: ConsultationStage | null) {
    const fixture = TestBed.createComponent(StageProgress);
    fixture.componentRef.setInput('stage', stage);
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  it('marks the steps done, current and pending', () => {
    const states = [...render('reading').querySelectorAll('li')].map((li) => li.dataset['state']);

    expect(states).toEqual(['done', 'done', 'current', 'pending', 'pending']);
  });

  it('announces only the stage that is happening now, as one short sentence', () => {
    const live = render('drafting').querySelector('[aria-live="polite"]')!;

    expect(live.textContent?.trim()).toBe('Redactando la respuesta');
    expect(live.getAttribute('role')).toBe('status');
  });

  it('says nothing before the first stage and does not duplicate the list for assistive technology', () => {
    const element = render(null);

    expect(element.querySelector('[aria-live]')?.textContent?.trim()).toBe('');
    expect(element.querySelector('ol')?.getAttribute('aria-hidden')).toBe('true');
  });

  it('shows the step of understanding a follow-up only for follow-ups', () => {
    const first = TestBed.createComponent(StageProgress);
    first.componentRef.setInput('stage', 'searching');
    first.detectChanges();
    const follow = TestBed.createComponent(StageProgress);
    follow.componentRef.setInput('stage', 'understanding');
    follow.componentRef.setInput('followUp', true);
    follow.detectChanges();

    expect((first.nativeElement as HTMLElement).textContent).not.toContain('seguimiento');
    expect((follow.nativeElement as HTMLElement).textContent).toContain(
      'Entendiendo su pregunta de seguimiento',
    );
  });
});
