import { Component, computed, input } from '@angular/core';
import { RouterLink } from '@angular/router';

import { ConsultationSource } from '../../../../core/api/models';
import { CiteButton } from '../../../../shared/ui/cite-button/cite-button';
import { ValiditySeal } from '../../../../shared/ui/validity-seal/validity-seal';
import { sealStatus } from '../../../../shared/util/verification';

/** What a reviewer flag means for a person who is about to rely on the text. */
const WARNINGS: Record<string, string> = {
  continuation_after_quote:
    'El texto continúa después de una cita textual: revise la disposición completa en la norma.',
  duplicate_unquoted_unit:
    'Esta disposición aparece repetida en la norma: contraste con el texto original.',
  annex_table_unstructured:
    'Es una tabla de un anexo sin estructurar: el texto puede estar desordenado; verifique en el PDF.',
};

/** Pages as a person writes them: "p. 12" or "pp. 12–13". */
export function pageLabel(start: number, end: number): string {
  return start === end ? `p. ${start}` : `pp. ${start}–${end}`;
}

/**
 * One source as the person sees it: the CITATION the server wrote (never the internal identifier), the page,
 * the validity seal, a link that opens the reader on the exact passage and the reader's own «Copiar cita»
 * (formal, with the edition and its verification status) and «Cita breve».
 */
@Component({
  selector: 'drtc-citation-chip',
  imports: [RouterLink, ValiditySeal, CiteButton],
  host: { class: 'chip' },
  template: `
    <div class="line">
      <a
        class="cite"
        [routerLink]="['/biblioteca', source().instrument_id]"
        [queryParams]="{ p: source().path, v: source().version_id }"
      >
        <span class="norm">{{ source().instrument_short_name }}</span>
        <span class="citation">{{ source().citation }}</span>
        <span class="page">{{ pages() }}</span>
        <span class="sr-only">: abrir en la norma</span>
      </a>
      <drtc-validity-seal [status]="seal()" />
      <drtc-cite-button class="copy" [citation]="citationText()" [subject]="source().citation" />
    </div>
    @for (note of notes(); track note) {
      <p class="note" role="note">{{ note }}</p>
    }
  `,
  styles: `
    :host {
      display: block;
      padding: 0.6rem 0.8rem;
      border: 1px solid var(--color-rule);
      border-radius: var(--radius-lg);
      background: var(--color-folio);
    }
    .line {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 0.4rem 0.75rem;
    }
    .cite {
      display: inline-flex;
      flex-wrap: wrap;
      align-items: baseline;
      gap: 0.1rem 0.6rem;
      color: var(--color-ink-600);
      text-decoration: none;
    }
    .norm {
      font-family: var(--font-mono);
      font-size: 0.75rem;
      font-weight: 500;
    }
    .citation {
      font-family: var(--font-serif);
      font-size: 0.95rem;
      text-decoration: underline;
      text-underline-offset: 3px;
    }
    .page {
      font-family: var(--font-mono);
      font-size: 0.75rem;
      color: var(--color-text-tertiary);
    }
    .copy {
      margin-left: auto;
    }
    .note {
      margin: 0.5rem 0 0;
      padding: 0.35rem 0.6rem;
      border: 1px solid var(--color-seal-unverified-rim, #d3a62a);
      border-radius: var(--radius-sm);
      background: var(--color-seal-unverified-soft);
      color: var(--color-seal-unverified);
      font-size: 0.8rem;
    }
  `,
})
export class CitationChip {
  readonly source = input.required<ConsultationSource>();

  protected readonly seal = computed(() =>
    sealStatus(this.source().verification_status, this.source().may_be_presented_as_current),
  );
  protected readonly pages = computed(() =>
    pageLabel(this.source().page_start, this.source().page_end),
  );
  protected readonly notes = computed(() =>
    this.source()
      .review_warnings.map((code) => WARNINGS[code])
      .filter((text): text is string => !!text),
  );

  protected readonly citationText = computed(() => ({
    short: this.source().citation,
    formal: this.source().citation_formal,
  }));
}
