import { computed, inject } from '@angular/core';
import { patchState, signalStore, withComputed, withMethods, withState } from '@ngrx/signals';
import { rxMethod } from '@ngrx/signals/rxjs-interop';
import { catchError, EMPTY, finalize, pipe, switchMap, tap } from 'rxjs';

import {
  Consultation,
  ConsultationEvent,
  ConsultationRedaction,
  ConsultationSource,
  ConsultationStage,
} from '../../../core/api/models';
import { toUserMessage } from '../../../core/http/problem-details';
import { ConsultationApi } from './consultation-api';

/** The server's own limit for a question (backend MAX_QUESTION_CHARS). */
export const MAX_QUESTION_LENGTH = 600;

type Status = 'idle' | 'streaming' | 'done' | 'error';

interface ConsultationState {
  readonly status: Status;
  /** The stage the server announced last (what is happening now). */
  readonly stage: ConsultationStage | null;
  /** The provisions found, as soon as the server has them (citations only, nothing that backs the answer yet). */
  readonly sources: readonly ConsultationSource[];
  readonly redactions: readonly ConsultationRedaction[];
  /** The final result: a validated answer or an abstention. */
  readonly result: Consultation | null;
  readonly error: string | null;
}

const initialState: ConsultationState = {
  status: 'idle',
  stage: null,
  sources: [],
  redactions: [],
  result: null,
  error: null,
};

const CUT_SHORT = 'La conexión se cerró antes de que terminara la respuesta. Intente nuevamente.';
const UNEXPECTED = 'Ocurrió un error inesperado. Intente nuevamente.';

/** Server messages written for people (the codes the use case emits on its own). */
const FRIENDLY_ERRORS: Record<string, string> = {
  consultation_busy: 'Hay muchas consultas en curso. Inténtelo de nuevo en unos segundos.',
};

/**
 * State of the «Consultas» page. One question, one answer: asking again replaces the one in flight
 * (switchMap unsubscribes, which aborts the request, and the server stops paying the provider), so a slow
 * answer can never overwrite a newer one. Exactly one terminal event counts; anything after it is ignored.
 * The question is only kept in memory, for «Reintentar»; it is never stored or put in an address.
 */
export const ConsultationStore = signalStore(
  withState(initialState),
  withComputed((store) => ({
    isStreaming: computed(() => store.status() === 'streaming'),
    answer: computed(() => store.result()?.answer ?? null),
    abstention: computed(() => store.result()?.abstention ?? null),
    generator: computed(() => store.result()?.generator ?? null),
    /** The sources to show: the final ones once they exist, the ones found so far before that. */
    shownSources: computed(() => store.result()?.sources ?? store.sources()),
  })),
  withMethods((store, api = inject(ConsultationApi)) => {
    let lastQuestion = '';

    function apply(event: ConsultationEvent): void {
      if (store.status() !== 'streaming') return; // after the terminal event nothing counts
      switch (event.type) {
        case 'stage':
          patchState(store, { stage: event.stage });
          break;
        case 'sources':
          patchState(store, { sources: event.sources, redactions: event.redactions });
          break;
        case 'answer':
        case 'abstention':
          patchState(store, { status: 'done', result: event, redactions: event.redactions });
          break;
        case 'error':
          patchState(store, {
            status: 'error',
            error: FRIENDLY_ERRORS[event.code] ?? UNEXPECTED,
          });
          break;
      }
    }

    const run = rxMethod<string>(
      pipe(
        switchMap((question) => {
          patchState(store, { ...initialState, status: 'streaming' });
          return api.stream(question).pipe(
            tap(apply),
            catchError((error: unknown) => {
              patchState(store, { status: 'error', error: toUserMessage(error) });
              return EMPTY;
            }),
            finalize(() => {
              // The stream ended without a terminal event (a proxy cut it): say so instead of hanging.
              if (store.status() === 'streaming') {
                patchState(store, { status: 'error', error: CUT_SHORT });
              }
            }),
          );
        }),
      ),
    );

    return {
      ask(question: string): void {
        const text = question.trim();
        if (!text) {
          patchState(store, initialState);
          return;
        }
        lastQuestion = text;
        run(text);
      },
      /** Ask exactly the same question again (the «Reintentar» button). */
      retry(): void {
        if (lastQuestion) run(lastQuestion);
      },
      reset(): void {
        lastQuestion = '';
        patchState(store, initialState);
      },
    };
  }),
);
