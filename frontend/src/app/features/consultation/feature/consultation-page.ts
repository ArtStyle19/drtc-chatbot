import {
  afterNextRender,
  Component,
  computed,
  effect,
  inject,
  Injector,
  signal,
  untracked,
  viewChild,
} from '@angular/core';
import { Title } from '@angular/platform-browser';

import { ConsultationStore, MAX_QUESTION_LENGTH } from '../data-access/consultation.store';
import { AbstentionNotice } from '../ui/abstention-notice/abstention-notice';
import { AnswerCard } from '../ui/answer-card/answer-card';
import { SourcesList } from '../ui/sources-list/sources-list';
import { StageProgress } from '../ui/stage-progress/stage-progress';

const REDACTION_LABELS: Record<string, string> = {
  dni: 'DNI',
  ruc: 'RUC',
  phone: 'teléfono',
  email: 'correo',
  plate: 'placa',
};

const EXAMPLES: readonly string[] = [
  '¿Cuándo se cancela la habilitación de un vehículo?',
  '¿Cuál es el plazo para interponer un recurso de apelación?',
  '¿Qué diferencia hay entre transporte público y privado de personas?',
];

/**
 * «Consultas»: one question, one answer written from the norms, every claim next to the words of the norm that
 * back it, or a clear abstention. The question is typed in a form and sent only when the person submits (nothing
 * is sent while typing). The answer is revealed complete and already validated by the server.
 */
@Component({
  selector: 'drtc-consultation-page',
  imports: [AbstentionNotice, AnswerCard, SourcesList, StageProgress],
  providers: [ConsultationStore],
  templateUrl: './consultation-page.html',
  styleUrl: './consultation-page.css',
})
export class ConsultationPage {
  protected readonly store = inject(ConsultationStore);
  private readonly title = inject(Title);
  private readonly injector = inject(Injector);
  private readonly answerCard = viewChild(AnswerCard);
  private readonly abstentionNotice = viewChild(AbstentionNotice);

  protected readonly maxLength = MAX_QUESTION_LENGTH;
  protected readonly examples = EXAMPLES;
  protected readonly question = signal('');
  protected readonly remaining = computed(() => this.maxLength - this.question().length);
  protected readonly canAsk = computed(() => !!this.question().trim() && !this.store.isStreaming());
  /** The question as it was SENT (the box may have been edited since). */
  private readonly asked = signal('');

  /**
   * What «Buscar en el texto» carries over: the asked question, and NOTHING if the server had to hide personal
   * data in it. The search page does not mask: it would put the DNI or the plate in the address and send it to
   * the external embeddings service (FR-027).
   */
  protected readonly handover = computed(() =>
    this.store.redactions().length === 0 ? this.asked() : '',
  );

  /** «Se ocultaron 2 datos personales (DNI, placa)»: counts and kinds only, never what was hidden. */
  protected readonly hidden = computed(() => {
    const redactions = this.store.redactions();
    if (redactions.length === 0) return '';
    const total = redactions.reduce((sum, r) => sum + r.count, 0);
    const kinds = redactions.map((r) => REDACTION_LABELS[r.kind] ?? r.kind).join(', ');
    return `Se ${total === 1 ? 'ocultó 1 dato personal' : `ocultaron ${total} datos personales`} (${kinds}) antes de buscar y de redactar.`;
  });

  constructor() {
    effect(() => {
      const status = this.store.status();
      const abstention = this.store.abstention();
      // The title says what happened, never what was asked.
      const what = status === 'done' ? (abstention ? 'Sin respuesta · ' : 'Respuesta · ') : '';
      this.title.setTitle(`${what}Consultas · DRTC Puno`);
    });

    // When the result is ready the focus goes to its heading: a screen reader starts at the answer.
    effect(() => {
      if (this.store.status() !== 'done') return;
      untracked(() =>
        afterNextRender(() => (this.answerCard() ?? this.abstentionNotice())?.focus(), {
          injector: this.injector,
        }),
      );
    });
  }

  protected onInput(event: Event): void {
    this.question.set((event.target as HTMLTextAreaElement).value);
  }

  protected useExample(example: string): void {
    this.question.set(example);
  }

  protected submit(event: Event): void {
    event.preventDefault();
    if (!this.canAsk()) return;
    this.asked.set(this.question().trim());
    this.store.ask(this.question());
  }
}
