import { Component, computed, input, output, signal } from '@angular/core';

import { FeedbackReason, Rating } from '../../../../core/api/models';
import { TurnVote } from '../../data-access/conversation';

export type VotedOutcome = 'answer' | 'partial' | 'abstention';

const REASONS: readonly { readonly key: FeedbackReason; readonly label: string }[] = [
  { key: 'citation_wrong', label: 'La cita no respalda lo que dice' },
  { key: 'incomplete', label: 'Falta algo importante' },
  { key: 'not_answered', label: 'No responde a mi pregunta' },
  { key: 'abstained_wrongly', label: 'No respondió, pero la norma sí lo trata' },
  { key: 'misunderstood', label: 'Entendió mal mi pregunta' },
  { key: 'other', label: 'Otro motivo' },
];

/** The reasons that fit a result: the same rules the server applies (it refuses the others). */
export function reasonsFor(outcome: VotedOutcome, followUp: boolean): FeedbackReason[] {
  return REASONS.map((r) => r.key).filter((key) => {
    if (key === 'citation_wrong' || key === 'incomplete') return outcome !== 'abstention';
    if (key === 'abstained_wrongly') return outcome === 'abstention';
    if (key === 'misunderstood') return followUp;
    return true;
  });
}

/**
 * «¿Le sirvió?»: 👍 in one click, 👎 with a reason in two (spec 006, SC-006). Only codes leave the page: the
 * server already knows, from the signed receipt, which result this is.
 */
@Component({
  selector: 'drtc-feedback-buttons',
  template: `
    <div class="ask" role="group" [attr.aria-labelledby]="questionId">
      <span class="question" [id]="questionId">¿Le sirvió?</span>
      <button
        type="button"
        class="choice"
        [attr.aria-pressed]="vote()?.rating === 'up'"
        [disabled]="expired()"
        (click)="up()"
      >
        <span aria-hidden="true">👍</span> Sí
      </button>
      <button
        type="button"
        class="choice"
        [attr.aria-pressed]="vote()?.rating === 'down' || choosing()"
        [attr.aria-expanded]="choosing()"
        [disabled]="expired()"
        (click)="choosing.set(true)"
      >
        <span aria-hidden="true">👎</span> No
      </button>
    </div>

    @if (choosing()) {
      <form class="reasons" (submit)="submitReason($event)">
        <fieldset>
          <legend>¿Por qué no le sirvió?</legend>
          @for (reason of reasons(); track reason.key) {
            <label class="reason">
              <input
                type="radio"
                name="motivo"
                [value]="reason.key"
                [checked]="picked() === reason.key"
                (change)="picked.set(reason.key)"
              />
              {{ reason.label }}
            </label>
          }
        </fieldset>
        <div class="actions">
          <button type="submit" class="send" [disabled]="!picked()">Enviar</button>
          <button type="button" class="cancel" (click)="choosing.set(false)">Cancelar</button>
        </div>
      </form>
    }

    <p class="status" role="status">{{ statusText() }}</p>
  `,
  styles: `
    :host {
      display: grid;
      gap: 0.5rem;
    }
    .ask {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 0.5rem;
    }
    .question {
      color: var(--color-text-secondary);
      font-size: 0.9rem;
    }
    .choice,
    .send,
    .cancel {
      padding: 0.3rem 0.8rem;
      border: 1px solid var(--color-rule-strong);
      border-radius: 999px;
      background: transparent;
      color: var(--color-ink-900);
      font: inherit;
      font-size: 0.9rem;
      cursor: pointer;
    }
    .choice[aria-pressed='true'] {
      border-color: var(--color-ink-600);
      background: var(--color-ink-100);
      font-weight: 600;
    }
    .choice:disabled,
    .send:disabled {
      opacity: 0.55;
      cursor: not-allowed;
    }
    .reasons fieldset {
      display: grid;
      gap: 0.35rem;
      margin: 0;
      padding: 0.75rem 1rem;
      border: 1px solid var(--color-rule);
      border-radius: var(--radius-md);
    }
    legend {
      padding: 0 0.25rem;
      color: var(--color-ink-900);
      font-size: 0.9rem;
      font-weight: 600;
    }
    .reason {
      display: flex;
      gap: 0.5rem;
      font-size: 0.9rem;
    }
    .actions {
      display: flex;
      gap: 0.5rem;
      margin-top: 0.5rem;
    }
    .send {
      border: 0;
      background: var(--color-ink-600);
      color: #fff;
      font-weight: 600;
    }
    .status {
      margin: 0;
      color: var(--color-text-secondary);
      font-size: 0.85rem;
    }
    .status:empty {
      display: none;
    }
  `,
})
export class FeedbackButtons {
  private static next = 0;
  protected readonly questionId = `voto-${++FeedbackButtons.next}`;

  readonly outcome = input.required<VotedOutcome>();
  readonly followUp = input(false);
  readonly vote = input<TurnVote | undefined>(undefined);
  readonly voted = output<{ rating: Rating; reason: FeedbackReason | null }>();

  protected readonly choosing = signal(false);
  protected readonly picked = signal<FeedbackReason | null>(null);
  protected readonly expired = computed(() => this.vote()?.status === 'expired');
  protected readonly reasons = computed(() => {
    const fit = new Set(reasonsFor(this.outcome(), this.followUp()));
    return REASONS.filter((r) => fit.has(r.key));
  });
  protected readonly statusText = computed(() => {
    switch (this.vote()?.status) {
      case 'sending':
        return 'Enviando su voto…';
      case 'sent':
        return 'Gracias: su voto quedó registrado. Puede cambiarlo.';
      case 'failed':
        return 'No se pudo registrar el voto. Inténtelo de nuevo.';
      case 'expired':
        return 'Ya no se puede votar esta respuesta: pasaron más de 24 horas.';
      default:
        return '';
    }
  });

  protected up(): void {
    this.choosing.set(false);
    this.voted.emit({ rating: 'up', reason: null });
  }

  protected submitReason(event: Event): void {
    event.preventDefault();
    const reason = this.picked();
    if (!reason) return;
    this.choosing.set(false);
    this.voted.emit({ rating: 'down', reason });
  }
}
