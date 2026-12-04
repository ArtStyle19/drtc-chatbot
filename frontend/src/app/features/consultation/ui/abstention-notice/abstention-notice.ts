import { Component, computed, ElementRef, input, output, viewChild } from '@angular/core';
import { RouterLink } from '@angular/router';

import {
  AbstentionReason,
  ConsultationAbstention,
  ConsultationSource,
} from '../../../../core/api/models';
import { SourcesList } from '../sources-list/sources-list';

/** Why the assistant did not answer, in its own words: five causes, five different things to do next. */
const TITLES: Record<AbstentionReason, string> = {
  out_of_scope: 'Fuera del alcance de las normas cargadas',
  insufficient_evidence: 'No hay disposiciones que respalden una respuesta',
  unsupported_claims: 'No se pudo comprobar la respuesta',
  search_degraded: 'La búsqueda por significado no está disponible',
  provider_failed: 'El servicio de respuestas no está disponible',
};

/** The causes where trying again later can help (the others would give the same result). */
const RETRYABLE: readonly AbstentionReason[] = ['search_degraded', 'provider_failed'];

@Component({
  selector: 'drtc-abstention-notice',
  imports: [RouterLink, SourcesList],
  host: { class: 'notice' },
  template: `
    <h2 #heading tabindex="-1" class="heading">{{ title() }}</h2>
    <p class="message">{{ abstention().message }}</p>
    @if (abstention().missing_information) {
      <p class="missing"><strong>Qué falta:</strong> {{ abstention().missing_information }}</p>
    }

    @if (related()) {
      <drtc-sources-list
        class="related"
        [sources]="sources()"
        title="Disposiciones halladas"
        note="Se muestran como referencia: no respaldan una respuesta."
      />
    }

    <div class="actions">
      @if (canRetry()) {
        <button type="button" class="retry" (click)="retried.emit()">Reintentar</button>
      }
      <a class="search" routerLink="/buscar" [state]="{ q: question() }">Buscar en el texto</a>
    </div>
  `,
  styles: `
    :host {
      display: block;
      padding: 1.25rem 1.5rem;
      border: 1px solid var(--color-rule-strong);
      border-radius: var(--radius-lg);
      background: var(--color-folio);
    }
    .heading {
      margin: 0;
      color: var(--color-ink-900);
      font-family: var(--font-serif);
      font-size: 1.3rem;
      font-weight: 400;
    }
    .heading:focus {
      outline: none;
    }
    .heading:focus-visible {
      outline: 2px solid var(--color-ink-600);
      outline-offset: 4px;
    }
    .message {
      margin: 0.6rem 0 0;
    }
    .missing {
      margin: 0.6rem 0 0;
      color: var(--color-text-secondary);
    }
    .related {
      display: block;
      margin-top: 1.2rem;
    }
    .actions {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 0.75rem 1.25rem;
      margin-top: 1.2rem;
    }
    .retry {
      padding: 0.45rem 0.9rem;
      border: 0;
      border-radius: var(--radius-md);
      background: var(--color-ink-600);
      color: #fff;
      font: inherit;
      font-weight: 600;
      cursor: pointer;
    }
    .search {
      color: var(--color-ink-600);
      font-weight: 600;
      text-decoration: underline;
      text-underline-offset: 3px;
    }
  `,
})
export class AbstentionNotice {
  readonly abstention = input.required<ConsultationAbstention>();
  readonly sources = input<readonly ConsultationSource[]>([]);
  /** Handed to the search page through the router state, never put in the address. */
  readonly question = input('');
  /** Only the latest result of the conversation can be asked again. */
  readonly retryable = input(true);
  readonly retried = output<void>();

  private readonly headingRef = viewChild.required<ElementRef<HTMLElement>>('heading');

  protected readonly title = computed(() => TITLES[this.abstention().reason]);
  protected readonly canRetry = computed(
    () => this.retryable() && RETRYABLE.includes(this.abstention().reason),
  );
  /** Only a degraded or failed consultation shows what it found; the other causes show nothing as support. */
  protected readonly related = computed(
    () => this.sources().length > 0 && RETRYABLE.includes(this.abstention().reason),
  );

  focus(): void {
    this.headingRef().nativeElement.focus();
  }
}
