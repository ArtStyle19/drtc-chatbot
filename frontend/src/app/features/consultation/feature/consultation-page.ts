import {
  afterNextRender,
  Component,
  computed,
  effect,
  ElementRef,
  inject,
  Injector,
  signal,
  untracked,
  viewChild,
  viewChildren,
} from '@angular/core';
import { Title } from '@angular/platform-browser';

import { ConsultationRedaction } from '../../../core/api/models';
import { ConsultationStore, MAX_QUESTION_LENGTH } from '../data-access/consultation.store';
import { ConversationTurn } from '../data-access/conversation';
import { AbstentionNotice } from '../ui/abstention-notice/abstention-notice';
import { AnswerCard } from '../ui/answer-card/answer-card';
import { SourcesList } from '../ui/sources-list/sources-list';
import { StageProgress } from '../ui/stage-progress/stage-progress';
import { FeedbackButtons, VotedOutcome } from '../ui/feedback-buttons/feedback-buttons';
import { UnderstoodNote } from '../ui/understood-note/understood-note';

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
 * «Consultas»: a conversation of this tab (spec 006). Each answer is written from the norms, every claim next to
 * the words of the norm that back it, or a clear abstention; a follow-up is understood with the earlier turns
 * and the screen says how. The question is typed in a form and sent only when the person submits (nothing is
 * sent while typing). The answer is revealed complete and already validated by the server.
 */
@Component({
  selector: 'drtc-consultation-page',
  imports: [
    AbstentionNotice,
    AnswerCard,
    FeedbackButtons,
    SourcesList,
    StageProgress,
    UnderstoodNote,
  ],
  providers: [ConsultationStore],
  templateUrl: './consultation-page.html',
  styleUrl: './consultation-page.css',
})
export class ConsultationPage {
  protected readonly store = inject(ConsultationStore);
  private readonly title = inject(Title);
  private readonly injector = inject(Injector);
  private readonly answerCards = viewChildren(AnswerCard);
  private readonly abstentionNotices = viewChildren(AbstentionNotice);
  private readonly box = viewChild.required<ElementRef<HTMLTextAreaElement>>('box');

  protected readonly maxLength = MAX_QUESTION_LENGTH;
  protected readonly examples = EXAMPLES;
  protected readonly question = signal('');
  protected readonly remaining = computed(() => this.maxLength - this.question().length);
  protected readonly canAsk = computed(() => !!this.question().trim() && !this.store.isStreaming());
  /** The question as it was SENT, while it is in flight (the box may have been edited since). */
  protected readonly asked = signal('');
  /** The person corrected how the last follow-up was understood: the next question is used as written. */
  protected readonly standalone = signal(false);

  /**
   * What «Buscar en el texto» carries over: the question that turn was answered with, and NOTHING if the server
   * had to hide personal data in it. The search page does not mask: it would put the DNI or the plate in the
   * address and send it to the external embeddings service (FR-027).
   */
  protected handoverOf(turn: ConversationTurn): string {
    if (turn.result.redactions.length > 0) return '';
    return turn.result.question?.used ?? turn.asked;
  }

  protected outcomeOf(turn: ConversationTurn): VotedOutcome {
    const answer = turn.result.answer;
    if (!answer) return 'abstention';
    return answer.omitted_claims > 0 ? 'partial' : 'answer';
  }

  /** «Se ocultaron 2 datos personales (DNI, placa)»: counts and kinds only, never what was hidden. */
  protected hiddenOf(redactions: readonly ConsultationRedaction[]): string {
    if (redactions.length === 0) return '';
    const total = redactions.reduce((sum, r) => sum + r.count, 0);
    const kinds = redactions.map((r) => REDACTION_LABELS[r.kind] ?? r.kind).join(', ');
    return `Se ${total === 1 ? 'ocultó 1 dato personal' : `ocultaron ${total} datos personales`} (${kinds}) antes de buscar y de redactar.`;
  }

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
      const last = this.store.turns().at(-1);
      untracked(() =>
        afterNextRender(
          () =>
            (last?.result.answer
              ? this.answerCards().at(-1)
              : this.abstentionNotices().at(-1)
            )?.focus(),
          { injector: this.injector },
        ),
      );
    });
  }

  protected onInput(event: Event): void {
    const value = (event.target as HTMLTextAreaElement).value;
    this.question.set(value);
    if (!value.trim()) this.standalone.set(false); // an emptied box is a new question
  }

  /** «Corregir cómo se entendió»: the complete question goes to the box, to be edited and sent as written. */
  protected correct(used: string): void {
    this.question.set(used);
    this.standalone.set(true);
    this.box().nativeElement.focus();
  }

  protected newConversation(): void {
    this.store.newConversation();
    this.asked.set('');
    this.question.set('');
    this.standalone.set(false);
    this.box().nativeElement.focus();
  }

  protected useExample(example: string): void {
    this.question.set(example);
  }

  protected submit(event: Event): void {
    event.preventDefault();
    if (!this.canAsk()) return;
    this.asked.set(this.question().trim());
    this.store.ask(this.question(), { standalone: this.standalone() });
    this.question.set(''); // the question moves to the conversation; the box is ready for the next one
    this.standalone.set(false);
  }
}
