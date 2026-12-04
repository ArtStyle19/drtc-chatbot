import { ComponentFixture, TestBed } from '@angular/core/testing';

import { FeedbackButtons, reasonsFor } from './feedback-buttons';

describe('FeedbackButtons', () => {
  let fixture: ComponentFixture<FeedbackButtons>;
  let emitted: { rating: string; reason: string | null }[];

  function render(outcome = 'answer', followUp = false, vote: unknown = undefined): HTMLElement {
    fixture = TestBed.createComponent(FeedbackButtons);
    fixture.componentRef.setInput('outcome', outcome);
    fixture.componentRef.setInput('followUp', followUp);
    fixture.componentRef.setInput('vote', vote);
    emitted = [];
    fixture.componentInstance.voted.subscribe((v) => emitted.push(v));
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  const button = (host: HTMLElement, text: string) =>
    [...host.querySelectorAll('button')].find((b) => b.textContent?.includes(text))!;

  it('a thumbs up is one click and carries no reason', () => {
    const host = render();

    button(host, 'Sí').click();

    expect(emitted).toEqual([{ rating: 'up', reason: null }]);
    expect(host.querySelector('[role="group"]')?.getAttribute('aria-labelledby')).toBeTruthy();
  });

  it('a thumbs down asks why, and sends only once a reason is chosen', () => {
    const host = render();

    button(host, 'No').click();
    fixture.detectChanges();
    expect(host.querySelector('legend')?.textContent).toContain('¿Por qué no le sirvió?');
    expect(button(host, 'Enviar').disabled).toBe(true);

    host.querySelector<HTMLInputElement>('input[value="incomplete"]')!.click();
    fixture.detectChanges();
    button(host, 'Enviar').click();
    fixture.detectChanges();

    expect(emitted).toEqual([{ rating: 'down', reason: 'incomplete' }]);
    expect(host.querySelector('fieldset')).toBeNull();
  });

  it('offers only the reasons that fit the result, like the server', () => {
    expect(reasonsFor('answer', false)).toEqual([
      'citation_wrong',
      'incomplete',
      'not_answered',
      'other',
    ]);
    expect(reasonsFor('abstention', true)).toEqual([
      'not_answered',
      'abstained_wrongly',
      'misunderstood',
      'other',
    ]);
  });

  it('says what happened to the vote, and an expired one cannot be changed', () => {
    expect(
      render('answer', false, { rating: 'up', reason: null, status: 'sent' }).textContent,
    ).toContain('su voto quedó registrado');
    const expired = render('answer', false, { rating: 'up', reason: null, status: 'expired' });

    expect(expired.textContent).toContain('pasaron más de 24 horas');
    expect(button(expired, 'Sí').disabled).toBe(true);
    expect(button(expired, 'Sí').getAttribute('aria-pressed')).toBe('true');
  });
});
