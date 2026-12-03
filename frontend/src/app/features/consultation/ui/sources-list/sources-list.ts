import { Component, input } from '@angular/core';

import { ConsultationSource } from '../../../../core/api/models';
import { CitationChip } from '../citation-chip/citation-chip';

/** The provisions found, listed with their citations as soon as the server has them (before any text is written). */
@Component({
  selector: 'drtc-sources-list',
  imports: [CitationChip],
  template: `
    @if (sources().length > 0) {
      <section [attr.aria-labelledby]="headingId">
        <h3 [id]="headingId" class="title">{{ title() }}</h3>
        @if (note()) {
          <p class="note">{{ note() }}</p>
        }
        <ul class="list">
          @for (source of sources(); track source.id) {
            <li><drtc-citation-chip [source]="source" /></li>
          }
        </ul>
      </section>
    }
  `,
  styles: `
    .title {
      margin: 0;
      color: var(--color-ink-900);
      font-size: 1rem;
      font-weight: 600;
    }
    .note {
      margin: 0.25rem 0 0;
      color: var(--color-text-secondary);
      font-size: 0.875rem;
    }
    .list {
      display: grid;
      gap: 0.5rem;
      margin: 0.6rem 0 0;
      padding: 0;
      list-style: none;
    }
  `,
})
export class SourcesList {
  readonly sources = input.required<readonly ConsultationSource[]>();
  readonly title = input('Disposiciones halladas');
  readonly note = input<string | null>(null);
  protected readonly headingId = `fuentes-${nextId++}`;
}

let nextId = 0;
