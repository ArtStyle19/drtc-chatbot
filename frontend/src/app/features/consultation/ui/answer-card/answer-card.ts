import { Component, computed, ElementRef, input, viewChild } from '@angular/core';

import {
  ConsultationAnswer,
  ConsultationClaim,
  ConsultationSource,
} from '../../../../core/api/models';
import { CitationChip } from '../citation-chip/citation-chip';

const SECTIONS = [
  { key: 'conclusion', title: 'Conclusión' },
  { key: 'legal_basis', title: 'Fundamento' },
  { key: 'analysis', title: 'Análisis' },
  { key: 'exceptions_and_limits', title: 'Excepciones y límites' },
] as const;

/** What kind of statement it is, in words (never only a colour): what the norm says vs. what is inferred. */
const KIND_LABELS: Record<ConsultationClaim['kind'], string> = {
  rule: 'Norma',
  interpretation: 'Interpretación',
  recommendation: 'Recomendación',
};

/**
 * The dictamen: Conclusión / Fundamento / Análisis / Excepciones y límites / Fuentes. Every claim shows the
 * words of the norm that back it next to the server's citation. It shows the evidence it rests on («3
 * disposiciones citadas · 0 verificadas como vigentes»), computed by the server, and NEVER a confidence figure
 * from the model. The sentence about validity is also the server's.
 */
@Component({
  selector: 'drtc-answer-card',
  imports: [CitationChip],
  host: { class: 'card' },
  template: `
    <h2 #heading tabindex="-1" class="heading">Respuesta</h2>
    <p class="aid">
      <strong>Herramienta orientativa:</strong> no es opinión legal oficial. Verifique cada cita en
      la norma.
    </p>

    @if (answer().omitted_claims > 0) {
      <p class="partial" role="note">{{ omittedNote() }}</p>
    }

    @for (section of sections; track section.key) {
      @if (claims(section.key).length > 0) {
        <section [attr.aria-labelledby]="'seccion-' + section.key" class="section">
          <h3 [id]="'seccion-' + section.key" class="title">{{ section.title }}</h3>
          <ul class="claims">
            @for (claim of claims(section.key); track $index) {
              <li class="claim">
                <p class="text">
                  <span class="kind" [attr.data-kind]="claim.kind">{{
                    kindLabel(claim.kind)
                  }}</span>
                  {{ claim.text }}
                </p>
                @for (cite of claim.citations; track $index) {
                  <p class="support">
                    @if (cite.quote) {
                      <q class="quote">{{ cite.quote }}</q>
                    }
                    <span class="where">{{ citation(cite.source_id) }}</span>
                  </p>
                }
              </li>
            }
          </ul>
        </section>
      }
    }

    <section aria-labelledby="seccion-fuentes" class="section">
      <h3 id="seccion-fuentes" class="title">Fuentes</h3>
      <p class="state">{{ stateLine() }}</p>
      <ul class="sources">
        @for (source of sources(); track source.id) {
          <li><drtc-citation-chip [source]="source" /></li>
        }
      </ul>
    </section>

    <p class="validity" role="note">{{ answer().validity_statement }}</p>
    <p class="disclaimer">{{ answer().disclaimer }}</p>
  `,
  styles: `
    :host {
      display: block;
      padding: 1.25rem 1.5rem;
      border: 1px solid var(--color-rule);
      border-radius: var(--radius-lg);
      background: var(--color-folio);
    }
    .heading {
      margin: 0;
      color: var(--color-ink-900);
      font-family: var(--font-serif);
      font-size: 1.4rem;
      font-weight: 400;
    }
    .heading:focus {
      outline: none;
    }
    .heading:focus-visible {
      outline: 2px solid var(--color-ink-600);
      outline-offset: 4px;
    }
    .aid {
      margin: 0.4rem 0 0;
      color: var(--color-text-secondary);
      font-size: 0.875rem;
    }
    .partial {
      margin: 0.8rem 0 0;
      padding: 0.5rem 0.75rem;
      border: 1px solid var(--color-rule-strong);
      border-radius: var(--radius-md);
      background: var(--color-seal-unverified-soft);
      color: var(--color-seal-unverified);
      font-size: 0.9rem;
    }
    .section {
      margin-top: 1.4rem;
    }
    .title {
      margin: 0;
      color: var(--color-ink-900);
      font-size: 1rem;
      font-weight: 700;
    }
    .claims,
    .sources {
      display: grid;
      gap: 0.9rem;
      margin: 0.6rem 0 0;
      padding: 0;
      list-style: none;
    }
    .text {
      margin: 0;
      font-family: var(--font-serif);
      font-size: 0.98rem;
      line-height: 1.65;
    }
    .kind {
      display: inline-block;
      margin-right: 0.4rem;
      padding: 0 0.4rem;
      border: 1px solid var(--color-rule-strong);
      border-radius: var(--radius-sm);
      color: var(--color-ink-600);
      font-family: var(--font-mono);
      font-size: 0.7rem;
      letter-spacing: 0.04em;
      text-transform: uppercase;
      vertical-align: middle;
    }
    .support {
      margin: 0.35rem 0 0 0.75rem;
      padding-left: 0.75rem;
      border-left: 3px solid var(--color-ink-600);
      color: var(--color-text-secondary);
      font-size: 0.875rem;
    }
    .quote {
      font-family: var(--font-serif);
      font-style: italic;
    }
    .where {
      display: block;
      margin-top: 0.15rem;
      font-family: var(--font-mono);
      font-size: 0.75rem;
      color: var(--color-text-tertiary);
    }
    .state {
      margin: 0.3rem 0 0;
      color: var(--color-text-secondary);
      font-size: 0.875rem;
    }
    .validity {
      margin: 1.2rem 0 0;
      padding: 0.6rem 0.8rem;
      border: 1px solid var(--color-rule-strong);
      border-radius: var(--radius-md);
      background: var(--color-seal-unverified-soft);
      color: var(--color-seal-unverified);
      font-size: 0.9rem;
    }
    .disclaimer {
      margin: 0.6rem 0 0;
      color: var(--color-text-tertiary);
      font-size: 0.8rem;
    }
  `,
})
export class AnswerCard {
  readonly answer = input.required<ConsultationAnswer>();
  readonly sources = input.required<readonly ConsultationSource[]>();

  private readonly headingRef = viewChild.required<ElementRef<HTMLElement>>('heading');
  protected readonly sections = SECTIONS;

  protected readonly omittedNote = computed(() => {
    const count = this.answer().omitted_claims;
    return count === 1
      ? 'Se omitió 1 afirmación que no se pudo respaldar.'
      : `Se omitieron ${count} afirmaciones que no se pudieron respaldar.`;
  });

  protected readonly stateLine = computed(() => {
    const state = this.answer().evidence_state;
    const provisions = state.cited === 1 ? 'disposición citada' : 'disposiciones citadas';
    const verified =
      state.verified_current === 1 ? 'verificada como vigente' : 'verificadas como vigentes';
    return `${state.cited} ${provisions} · ${state.verified_current} ${verified}`;
  });

  /** The page moves the focus here when the answer is ready, so a screen reader starts at the result. */
  focus(): void {
    this.headingRef().nativeElement.focus();
  }

  protected claims(key: (typeof SECTIONS)[number]['key']): readonly ConsultationClaim[] {
    return this.answer().sections[key];
  }

  protected kindLabel(kind: ConsultationClaim['kind']): string {
    return KIND_LABELS[kind];
  }

  /** The citation the SERVER wrote for the source a claim points to (never the identifier E1). */
  protected citation(sourceId: string): string {
    const source = this.sources().find((s) => s.id === sourceId);
    return source ? `${source.citation} · ${source.instrument_short_name}` : '';
  }
}
