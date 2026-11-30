import { Component, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';

import { AbstentionReason, ConsultationClaim } from '../../../core/api/models';
import { ConsultationStore, MAX_QUESTION_LENGTH } from '../data-access/consultation.store';

const SECTIONS = [
  { key: 'conclusion', title: 'Conclusión' },
  { key: 'legal_basis', title: 'Fundamento' },
  { key: 'analysis', title: 'Análisis' },
  { key: 'exceptions_and_limits', title: 'Excepciones y límites' },
] as const;

const REDACTION_LABELS: Record<string, string> = {
  dni: 'DNI',
  ruc: 'RUC',
  phone: 'teléfono',
  email: 'correo',
  plate: 'placa',
};

const ABSTENTION_TITLES: Record<AbstentionReason, string> = {
  out_of_scope: 'Fuera del alcance de las normas cargadas',
  insufficient_evidence: 'No hay disposiciones que respalden una respuesta',
  unsupported_claims: 'No se pudo comprobar la respuesta',
  search_degraded: 'La búsqueda por significado no está disponible',
  provider_failed: 'El servicio de respuestas no está disponible',
};

/**
 * «Consultas»: one question, one answer written from the norms, every claim next to the words of the
 * norm that back it, or a clear abstention. Minimal slice of spec 005: the final result in plain text;
 * the dictamen card, the stages and the source chips arrive with the frontend stage.
 */
@Component({
  selector: 'drtc-consultation-page',
  imports: [RouterLink],
  providers: [ConsultationStore],
  templateUrl: './consultation-page.html',
})
export class ConsultationPage {
  protected readonly store = inject(ConsultationStore);
  protected readonly maxLength = MAX_QUESTION_LENGTH;
  protected readonly sections = SECTIONS;
  protected readonly question = signal('');
  protected readonly remaining = computed(() => this.maxLength - this.question().length);

  protected readonly abstentionTitle = computed(() => {
    const abstention = this.store.abstention();
    return abstention ? ABSTENTION_TITLES[abstention.reason] : '';
  });
  protected readonly hidden = computed(() =>
    this.store
      .redactions()
      .map((r) => `${r.count} ${REDACTION_LABELS[r.kind] ?? r.kind}`)
      .join(', '),
  );

  protected claims(key: (typeof SECTIONS)[number]['key']): readonly ConsultationClaim[] {
    return this.store.answer()?.sections[key] ?? [];
  }

  protected citation(sourceId: string): string {
    return this.store.sources().find((s) => s.id === sourceId)?.citation ?? '';
  }

  protected onInput(event: Event): void {
    this.question.set((event.target as HTMLTextAreaElement).value);
  }

  protected submit(event: Event): void {
    event.preventDefault();
    this.store.ask(this.question());
  }
}
