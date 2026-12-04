import { Component, computed, input } from '@angular/core';

import { ConsultationStage } from '../../../../core/api/models';

const STAGES: readonly { readonly key: ConsultationStage; readonly label: string }[] = [
  { key: 'redacting', label: 'Protegiendo datos personales' },
  { key: 'understanding', label: 'Entendiendo su pregunta de seguimiento' },
  { key: 'searching', label: 'Buscando en las normas' },
  { key: 'reading', label: 'Leyendo las disposiciones halladas' },
  { key: 'drafting', label: 'Redactando la respuesta' },
  { key: 'validating', label: 'Comprobando cada cita contra el texto de la norma' },
];

/**
 * Where the consultation is. The visual list shows all the steps; the live region announces ONLY the change
 * of stage (one short sentence), never every source that arrives, so a screen reader is not flooded.
 */
@Component({
  selector: 'drtc-stage-progress',
  template: `
    <p class="sr-only" role="status" aria-live="polite">{{ announcement() }}</p>
    <ol class="steps" aria-hidden="true">
      @for (step of steps(); track step.key) {
        <li class="step" [attr.data-state]="step.state">{{ step.label }}</li>
      }
    </ol>
  `,
  styles: `
    .steps {
      display: grid;
      gap: 0.35rem;
      margin: 0;
      padding: 0;
      list-style: none;
    }
    .step {
      color: var(--color-text-tertiary);
      font-size: 0.9rem;
    }
    .step::before {
      content: '○ ';
    }
    .step[data-state='done'] {
      color: var(--color-text-secondary);
    }
    .step[data-state='done']::before {
      content: '✓ ';
    }
    .step[data-state='current'] {
      color: var(--color-ink-900);
      font-weight: 600;
    }
    .step[data-state='current']::before {
      content: '● ';
      animation: pulse 1.4s ease-in-out infinite;
    }
    @keyframes pulse {
      50% {
        opacity: 0.35;
      }
    }
    @media (prefers-reduced-motion: reduce) {
      .step[data-state='current']::before {
        animation: none;
      }
    }
  `,
})
export class StageProgress {
  readonly stage = input<ConsultationStage | null>(null);
  /** A follow-up has one more step: understanding it (spec 006). A first question never shows it. */
  readonly followUp = input(false);

  private readonly shown = computed(() =>
    this.followUp() ? STAGES : STAGES.filter((step) => step.key !== 'understanding'),
  );
  protected readonly steps = computed(() => {
    const stages = this.shown();
    const current = stages.findIndex((step) => step.key === this.stage());
    return stages.map((step, index) => ({
      ...step,
      state: index < current ? 'done' : index === current ? 'current' : 'pending',
    }));
  });
  protected readonly announcement = computed(
    () => STAGES.find((step) => step.key === this.stage())?.label ?? '',
  );
}
