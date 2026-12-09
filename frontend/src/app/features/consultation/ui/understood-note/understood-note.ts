import { Component, computed, input, output } from '@angular/core';

import { UnderstandingCause, UnderstandingMode } from '../../../../core/api/models';

/**
 * How a follow-up was understood (spec 006, FR-007): the complete question the server searched with, so the
 * person can see it and correct it. Shown only when that is not what they wrote.
 */
@Component({
  selector: 'drtc-understood-note',
  template: `
    @if (mode() === 'reformulated') {
      <p class="note">
        Entendí su pregunta como: <q class="used">{{ used() }}</q>
      </p>
    } @else if (mode() === 'combined') {
      <p class="note">
        No pude reformular su pregunta{{ why() }}: busqué con ella y con la anterior juntas.
      </p>
    }
    @if (correctable() && (mode() === 'reformulated' || mode() === 'combined')) {
      <button type="button" class="correct" (click)="corrected.emit(used())">
        Corregir cómo se entendió
      </button>
    }
  `,
  styles: `
    :host {
      display: flex;
      flex-wrap: wrap;
      align-items: baseline;
      gap: 0.25rem 0.75rem;
    }
    .note {
      margin: 0;
      color: var(--color-text-secondary);
      font-size: 0.9rem;
    }
    .used {
      color: var(--color-ink-900);
      font-style: italic;
    }
    .correct {
      padding: 0;
      border: 0;
      background: none;
      color: var(--color-ink-600);
      font: inherit;
      font-size: 0.85rem;
      text-decoration: underline;
      cursor: pointer;
    }
  `,
})
export class UnderstoodNote {
  readonly used = input.required<string>();
  readonly mode = input.required<UnderstandingMode>();
  readonly cause = input<UnderstandingCause | null>(null);
  /** Only the last turn can be corrected (it is what the next question builds on). */
  readonly correctable = input(false);
  readonly corrected = output<string>();

  protected readonly why = computed(() => {
    switch (this.cause()) {
      case 'timeout':
        return ' a tiempo';
      case 'failed':
      case 'not_configured':
        return ' (el servicio no estaba disponible)';
      default:
        return '';
    }
  });
}
